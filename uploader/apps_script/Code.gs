/**
 * 粗品切り抜き（@soshinagachi）Shorts 予約投稿 — Google Apps Script 版
 *
 * PCなしで、Googleドライブの inbox に置かれた動画を YouTube に予約アップロードし、
 * 公開されたら出典コメントを投稿する。15分ごとに tick() が自動で動く。
 *
 * ドライブの置き場: マイドライブ/youtube/uploader/soshinagachi/
 *   inbox/<投稿ID>/      ← クラウドのClaudeが置く
 *     video.mp4.part000, part001, ...  （約2.75MBずつに分けた動画。クラウドからの送信上限のため。
 *                                       最後以外は 256KiB の倍数。YouTube の分割アップロードでそのまま送る）
 *     upload_config.json               （最後に置く。これがあれば「置き終わった」の合図）
 *   processing/  ← アップロード済み・コメント待ち
 *   completed/   ← 完了
 *   failed/      ← 失敗（status.json の error に理由）
 *
 * upload_config.json:
 *   { "title": "...", "description": "...", "tags": ["..."],
 *     "publish_at": "2026-12-03T19:00:00+09:00",
 *     "comment": { "enabled": true, "text": "出典：..." },
 *     "video": { "parts": [{"name": "video.mp4.part000", "sha256": "..."}, ...], "size": 9397967 } }
 *
 * ログインの方式（スクリプトプロパティ AUTH_MODE）:
 *   "script"（既定）: このスクリプトを実行するGoogleアカウントのメインのチャンネルに投稿
 *   "oauth2"        : ブランドアカウントのチャンネルに投稿する時。CLIENT_ID / CLIENT_SECRET を
 *                     スクリプトプロパティに入れ、showAuthUrl() で表示されるURLからチャンネルを選んで許可
 */

const FOLDERS = {
  inbox: '18mTr9OtWFkfadaejYmEis_IRbPsvYxuB',
  processing: '1bistSgbI3EmOhHcAieiOh-MnBPjP4XOx',
  completed: '1_2H7tMDHPXCaFq2izY_SvaXQkjqlnVMp',
  failed: '1xoGvq6cbRrS9FJoECEkiDVKmXzltcLZc',
  test: '1mBg4HUUtQU5mJuQ6P2FQI9wnqcUtlOyJ',   // testUpload() 用（自動実行は見ない）
  stats: '1UukWpBsnlkuneYfKbhAWMqMwdUxS_PMB',  // collectStats() が毎日の数字を書き出す
};
// 同じ中身を、リンク共有の soshina-clip/stats_latest.json にも上書きする（ID が変わらないので、クラウドの定期タスクが直接読める）
const STATS_LATEST_FILE = '1h6xSRhtFBA9WdtBGbCMdwlmf8WZeiR-c';
const MAX_UPLOADS_PER_RUN = 2;          // 1回の実行は6分まで。動画2本なら余裕がある（APIの上限も1日6本ほど）
const MIN_LEAD_MINUTES = 30;            // 公開まで30分を切った投稿はアップロードしない（最終確認の時間を残す）
const GIVE_UP_HOURS_AFTER_PUBLISH = 48; // 公開予定から48時間たっても公開にならなければ失敗扱い
const CATEGORY_ID = '24';               // エンタメ

// ───────────────────────── 入口 ─────────────────────────

/** 最初に1回だけ実行：15分ごとの自動実行を登録する */
function setup() {
  ScriptApp.getProjectTriggers().forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('tick').timeBased().everyMinutes(15).create();
  ScriptApp.newTrigger('collectStats').timeBased().everyDays(1).atHour(6).create(); // 毎朝6時台に数字を集める
  Object.keys(FOLDERS).forEach(k => DriveApp.getFolderById(FOLDERS[k]).getName()); // 権限とIDの確認
  getToken_(); // ログインできるか確認
  Logger.log('OK: 15分ごとの自動実行と、毎朝の数字集めを登録しました');
}

/** 15分ごとに動く本体 */
function tick() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(1000)) return; // 前回の実行がまだ動いている
  try {
    processInbox_();
    processComments_();
  } finally {
    lock.releaseLock();
  }
}

// ───────────────────────── アップロード ─────────────────────────

function processInbox_() {
  const it = DriveApp.getFolderById(FOLDERS.inbox).getFolders();
  let done = 0;
  while (it.hasNext() && done < MAX_UPLOADS_PER_RUN) {
    const folder = it.next();
    const cfgFile = findFile_(folder, 'upload_config.json');
    if (!cfgFile) continue; // まだ置いている途中
    if (findFile_(folder, 'status.json')) continue;
    try {
      const cfg = JSON.parse(cfgFile.getBlob().getDataAsString('UTF-8'));
      validate_(cfg);
      const video = loadParts_(folder, cfg.video);
      const videoId = uploadVideo_(video, cfg);
      const withComment = !!(cfg.comment && cfg.comment.enabled && cfg.comment.text);
      writeStatus_(folder, {
        status: withComment ? 'comment_pending' : 'completed',
        youtube_video_id: videoId,
        publish_at: cfg.publish_at,
        uploaded_at: new Date().toISOString(),
        comment_posted: false,
      });
      cfg.video.parts.forEach(p => { const f = findFile_(folder, p.name || p); if (f) f.setTrashed(true); });
      folder.moveTo(DriveApp.getFolderById(withComment ? FOLDERS.processing : FOLDERS.completed));
      Logger.log(`予約アップロード完了: ${folder.getName()} → https://youtu.be/${videoId} （公開 ${cfg.publish_at}）`);
    } catch (e) {
      fail_(folder, e);
    }
    done++;
  }
}

function validate_(cfg) {
  if (!cfg.title || cfg.title.length > 100) throw new Error('title が空か100文字を超えています');
  if (!cfg.publish_at) throw new Error('publish_at がありません');
  const t = new Date(cfg.publish_at);
  if (isNaN(t)) throw new Error(`publish_at の形式が不正です: ${cfg.publish_at}`);
  if (t.getTime() - Date.now() < MIN_LEAD_MINUTES * 60 * 1000) {
    throw new Error(`公開時刻 ${cfg.publish_at} まで${MIN_LEAD_MINUTES}分を切っています（過去を含む）`);
  }
  if (!cfg.video || !cfg.video.parts || !cfg.video.parts.length) throw new Error('video.parts がありません');
}

/** 分割された動画の部品を確かめる（大きさ・部品ごとの SHA-256） */
function loadParts_(folder, video) {
  const parts = video.parts.map((p, i) => {
    const name = typeof p === 'string' ? p : p.name;
    const f = findFile_(folder, name);
    if (!f) throw new Error(`動画の一部が見つかりません: ${name}`);
    const blob = f.getBlob();
    if (p.sha256) {
      const hex = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, blob.getBytes())
        .map(b => ('0' + (b & 0xff).toString(16)).slice(-2)).join('');
      if (hex !== p.sha256) throw new Error(`動画の一部が壊れています: ${name}`);
    }
    return blob;
  });
  const total = parts.reduce((n, b) => n + b.getBytes().length, 0);
  if (video.size && total !== video.size) throw new Error(`動画の大きさが違います: ${total} / ${video.size}`);
  return { parts: parts, size: total };
}

/**
 * YouTube に非公開でアップロードし、publish_at に公開する予約を入れる。
 * 動画は「分割アップロード（resumable）」で部品ごとに送るので、1本につなぎ直さない。
 * 部品の大きさは最後以外 256KiB の倍数（クラウド側の stage_post.py がそう分けている）
 */
function uploadVideo_(video, cfg) {
  let description = cfg.description || '';
  if (!/#shorts/i.test(description)) description += (description ? '\n\n' : '') + '#shorts';
  const meta = {
    snippet: { title: cfg.title, description: description, tags: cfg.tags || [], categoryId: CATEGORY_ID },
    status: { privacyStatus: 'private', selfDeclaredMadeForKids: false },
  };
  if (cfg.publish_at) meta.status.publishAt = new Date(cfg.publish_at).toISOString(); // 無ければ非公開のまま
  const init = UrlFetchApp.fetch(
    'https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status', {
      method: 'post', muteHttpExceptions: true, contentType: 'application/json; charset=UTF-8',
      payload: JSON.stringify(meta),
      headers: { Authorization: 'Bearer ' + getToken_(),
                 'X-Upload-Content-Length': String(video.size), 'X-Upload-Content-Type': 'video/mp4' },
    });
  if (init.getResponseCode() >= 300) throw new Error(`アップロード開始 ${init.getResponseCode()}: ${init.getContentText().slice(0, 500)}`);
  const session = init.getAllHeaders()['Location'] || init.getAllHeaders()['location'];
  if (!session) throw new Error('アップロード先のURLが返ってきませんでした');
  let start = 0, last = null;
  video.parts.forEach(blob => {
    const bytes = blob.getBytes(), end = start + bytes.length - 1;
    last = UrlFetchApp.fetch(session, {
      method: 'put', muteHttpExceptions: true, contentType: 'video/mp4', payload: bytes,
      headers: { Authorization: 'Bearer ' + getToken_(), 'Content-Range': `bytes ${start}-${end}/${video.size}` },
    });
    const code = last.getResponseCode();
    if (code !== 308 && code !== 200 && code !== 201) {
      throw new Error(`動画の送信 ${code}（${start}-${end}）: ${last.getContentText().slice(0, 500)}`);
    }
    start = end + 1;
  });
  const res = JSON.parse(last.getContentText() || '{}');
  if (!res.id) throw new Error('アップロードの応答に動画IDがありません: ' + last.getContentText().slice(0, 300));
  return res.id;
}

// ───────────────────────── 出典コメント ─────────────────────────

function processComments_() {
  const it = DriveApp.getFolderById(FOLDERS.processing).getFolders();
  while (it.hasNext()) {
    const folder = it.next();
    try {
      const st = readJson_(folder, 'status.json');
      const cfg = readJson_(folder, 'upload_config.json');
      if (!st || st.status !== 'comment_pending') continue;
      const publishAt = new Date(st.publish_at).getTime();
      if (Date.now() < publishAt) continue; // まだ公開前
      const r = api_('get', `https://www.googleapis.com/youtube/v3/videos?part=status&id=${st.youtube_video_id}`);
      if (!r.items || !r.items.length) throw new Error('動画が見つかりません（YouTube Studio で削除された可能性）');
      const privacy = r.items[0].status.privacyStatus;
      if (privacy !== 'public') {
        if (Date.now() - publishAt > GIVE_UP_HOURS_AFTER_PUBLISH * 3600 * 1000) {
          throw new Error(`公開予定から${GIVE_UP_HOURS_AFTER_PUBLISH}時間たっても公開されていません（現在: ${privacy}）`);
        }
        continue;
      }
      api_('post', 'https://www.googleapis.com/youtube/v3/commentThreads?part=snippet', {
        contentType: 'application/json',
        payload: JSON.stringify({ snippet: { videoId: st.youtube_video_id,
          topLevelComment: { snippet: { textOriginal: cfg.comment.text } } } }),
      });
      st.status = 'completed'; st.comment_posted = true; st.completed_at = new Date().toISOString();
      writeStatus_(folder, st);
      folder.moveTo(DriveApp.getFolderById(FOLDERS.completed));
      Logger.log(`出典コメント投稿: ${folder.getName()} (${st.youtube_video_id})`);
    } catch (e) {
      fail_(folder, e);
    }
  }
}

// ───────────────────────── 数字とコメントを集める（毎朝） ─────────────────────────

/**
 * チャンネルの全動画の再生数・高評価・コメント数、アナリティクス（平均視聴率・登録者増など）、
 * 直近14日に公開した動画の上位コメントを、ドライブの stats/stats_YYYY-MM-DD.json に書き出す。
 * クラウドの Claude がこれを読んで振り返りに使う。
 */
function collectStats() {
  const out = { collected_at: new Date().toISOString(), channel: null, videos: [], analytics: null, comments: {}, errors: [] };
  const ch = api_('get', 'https://www.googleapis.com/youtube/v3/channels?part=snippet,statistics,contentDetails&mine=true');
  const c = (ch.items || [])[0];
  if (!c) throw new Error('チャンネルが見つかりません');
  out.channel = { id: c.id, title: c.snippet.title, subscribers: +c.statistics.subscriberCount,
                  views: +c.statistics.viewCount, videos: +c.statistics.videoCount };
  // 全動画（最大500本）
  const ids = [];
  let token = '';
  do {
    const r = api_('get', 'https://www.googleapis.com/youtube/v3/playlistItems?part=contentDetails&maxResults=50&playlistId=' +
      c.contentDetails.relatedPlaylists.uploads + (token ? '&pageToken=' + token : ''));
    (r.items || []).forEach(it => ids.push(it.contentDetails.videoId));
    token = r.nextPageToken || '';
  } while (token && ids.length < 500);
  for (let i = 0; i < ids.length; i += 50) {
    const r = api_('get', 'https://www.googleapis.com/youtube/v3/videos?part=snippet,statistics,contentDetails,status&id=' + ids.slice(i, i + 50).join(','));
    (r.items || []).forEach(v => out.videos.push({
      id: v.id, title: v.snippet.title, published_at: v.snippet.publishedAt, duration: v.contentDetails.duration,
      privacy: v.status.privacyStatus, publish_at: v.status.publishAt || null,
      views: +(v.statistics.viewCount || 0), likes: +(v.statistics.likeCount || 0), comments: +(v.statistics.commentCount || 0),
    }));
  }
  // アナリティクス（動画ごと）。YouTube Analytics API が有効でないと失敗するので、失敗しても他は書き出す
  try {
    const today = Utilities.formatDate(new Date(), 'Asia/Tokyo', 'yyyy-MM-dd');
    out.analytics = api_('get', 'https://youtubeanalytics.googleapis.com/v2/reports?ids=channel==MINE' +
      '&startDate=2015-01-01&endDate=' + today + '&dimensions=video&sort=-views&maxResults=200' +
      '&metrics=views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,likes,comments,shares');
  } catch (e) { out.errors.push('analytics: ' + e.message); }
  // 直近14日に公開した動画の上位コメント
  const since = Date.now() - 14 * 24 * 3600 * 1000;
  out.videos.filter(v => v.privacy === 'public' && new Date(v.published_at).getTime() > since).forEach(v => {
    try {
      const r = api_('get', 'https://www.googleapis.com/youtube/v3/commentThreads?part=snippet&order=relevance&maxResults=20&textFormat=plainText&videoId=' + v.id);
      out.comments[v.id] = (r.items || []).map(t => {
        const s = t.snippet.topLevelComment.snippet;
        return { text: s.textDisplay, likes: s.likeCount, at: s.publishedAt };
      });
    } catch (e) { out.errors.push(`comments ${v.id}: ${e.message}`); }
  });
  const name = 'stats_' + Utilities.formatDate(new Date(), 'Asia/Tokyo', 'yyyy-MM-dd') + '.json';
  const folder = DriveApp.getFolderById(FOLDERS.stats);
  const old = findFile_(folder, name);
  const text = JSON.stringify(out, null, 1);
  if (old) old.setContent(text); else folder.createFile(name, text, 'application/json');
  try { DriveApp.getFileById(STATS_LATEST_FILE).setContent(text); } catch (e) { Logger.log('stats_latest.json を更新できません: ' + e.message); }
  Logger.log(`数字を書き出しました: ${name}（動画 ${out.videos.length} 本、登録者 ${out.channel.subscribers}）`);
}

// ───────────────────────── YouTube API ─────────────────────────

function api_(method, url, opts) {
  const res = UrlFetchApp.fetch(url, Object.assign({
    method: method, muteHttpExceptions: true,
    headers: { Authorization: 'Bearer ' + getToken_() },
  }, opts || {}));
  const code = res.getResponseCode(), text = res.getContentText();
  if (code >= 300) throw new Error(`YouTube API ${code}: ${text.slice(0, 500)}`);
  return text ? JSON.parse(text) : {};
}

function getToken_() {
  const mode = PropertiesService.getScriptProperties().getProperty('AUTH_MODE') || 'script';
  if (mode === 'script') return ScriptApp.getOAuthToken();
  const svc = oauthService_();
  if (!svc.hasAccess()) throw new Error('YouTube のログインが切れています。showAuthUrl() を実行して許可し直してください');
  return svc.getAccessToken();
}

// ── ブランドアカウント用（AUTH_MODE=oauth2）──

function oauthService_() {
  const p = PropertiesService.getScriptProperties();
  return OAuth2.createService('youtube')
    .setAuthorizationBaseUrl('https://accounts.google.com/o/oauth2/auth')
    .setTokenUrl('https://oauth2.googleapis.com/token')
    .setClientId(p.getProperty('CLIENT_ID'))
    .setClientSecret(p.getProperty('CLIENT_SECRET'))
    .setCallbackFunction('authCallback')
    .setPropertyStore(PropertiesService.getUserProperties())
    .setScope('https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.force-ssl ' +
              'https://www.googleapis.com/auth/yt-analytics.readonly')
    .setParam('access_type', 'offline')
    .setParam('prompt', 'consent');
}

/**
 * 別のGoogleアカウント（またはブランドアカウント）のチャンネルに投稿する時に使う。
 * 1回目：ログの「リダイレクトURI」を Google Cloud の OAuth クライアントに登録する
 * 2回目（CLIENT_ID / CLIENT_SECRET を入れた後）：ログのURLを開き、YouTube 側のアカウントでログインしてチャンネルを選ぶ
 */
function showAuthUrl() {
  Logger.log('① Google Cloud の「承認済みのリダイレクト URI」に登録するURL:\n' + OAuth2.getRedirectUri());
  const p = PropertiesService.getScriptProperties();
  if (!p.getProperty('CLIENT_ID') || !p.getProperty('CLIENT_SECRET')) {
    Logger.log('② スクリプト プロパティに CLIENT_ID と CLIENT_SECRET を入れてから、もう一度 showAuthUrl を実行してください');
    return;
  }
  Logger.log('② このURLを開き、YouTube チャンネルのある Google アカウントでログインして、チャンネルを選んで許可:\n' +
             oauthService_().getAuthorizationUrl());
}

/** やり直したい時：保存されている YouTube 側のログインを消す */
function resetAuth() {
  oauthService_().reset();
  Logger.log('YouTube 側のログインを消しました。showAuthUrl からやり直してください');
}

function authCallback(request) {
  const ok = oauthService_().handleCallback(request);
  return HtmlService.createHtmlOutput(ok ? '許可できました。このタブは閉じてOKです。' : '許可されませんでした。');
}

/**
 * 動作テスト：ドライブの test フォルダの動画を「非公開・予約なし」でアップロードする。
 * 公開はされない。確認できたら YouTube Studio でテスト動画を削除する
 */
function testUpload() {
  const folder = DriveApp.getFolderById(FOLDERS.test);
  const cfg = readJson_(folder, 'upload_config.json');
  const video = loadParts_(folder, cfg.video);
  const id = uploadVideo_(video, { title: '【テスト・削除してOK】' + cfg.title, description: 'アップロードの動作テスト',
                                   tags: [], publish_at: null });
  Logger.log(`テストアップロード成功（非公開）: https://youtu.be/${id}  ← YouTube Studio で確認して削除してください`);
}

/** 投稿先のチャンネル名を確かめる（setup の後に1回実行すると安心） */
function whoAmI() {
  const r = api_('get', 'https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true');
  Logger.log((r.items || []).map(c => `${c.snippet.title} (${c.id})`).join('\n') || 'チャンネルが見つかりません');
}

// ───────────────────────── 小道具 ─────────────────────────

function findFile_(folder, name) {
  const it = folder.getFilesByName(name);
  return it.hasNext() ? it.next() : null;
}

function readJson_(folder, name) {
  const f = findFile_(folder, name);
  return f ? JSON.parse(f.getBlob().getDataAsString('UTF-8')) : null;
}

function writeStatus_(folder, st) {
  const f = findFile_(folder, 'status.json');
  const text = JSON.stringify(st, null, 2);
  if (f) f.setContent(text); else folder.createFile('status.json', text, 'application/json');
}

function fail_(folder, e) {
  Logger.log(`失敗: ${folder.getName()}: ${e.message}`);
  const st = readJson_(folder, 'status.json') || {};
  st.status = 'failed'; st.error = String(e.message || e); st.failed_at = new Date().toISOString();
  writeStatus_(folder, st);
  folder.moveTo(DriveApp.getFolderById(FOLDERS.failed));
}
