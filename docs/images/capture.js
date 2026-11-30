// Takes the screenshots in docs/images from a forum filled by `manage.py demo_data`.
//
//   python manage.py migrate && python manage.py demo_data
//   python manage.py runserver            # in another terminal
//   NODE_PATH=$(npm root -g) node docs/images/capture.js docs/images [core,themes,toast,member,mod,admin,donations,phone]
//
// "donations" first needs `python manage.py shell < docs/images/donation_preview.py`
// (made-up sandbox settings), and runs `manage.py donation_enroll Kestrel` itself
// (PYTHON picks the interpreter, default "python").
//
// Needs Node and Playwright (npm install -g playwright && npx playwright install chromium).
const { chromium, devices } = require('playwright');
const B = process.env.FORUM_URL || 'http://localhost:8000', OUT = process.argv[2] || 'docs/images';
async function login(ctx, name) {
  const p = await ctx.newPage();
  await p.goto(B + '/login/'); await p.fill('#id_username', name); await p.fill('#id_password', 'demo');
  await Promise.all([p.waitForNavigation(), p.click('button.primary')]);
  return p;
}
async function theme(p, key) {
  // Picking a theme submits the form straight away (static/js/embeds.js).
  await p.goto(B + '/');
  await Promise.all([p.waitForNavigation(), p.selectOption('#theme-select', key)]);
}
// Addresses of the sample topics and conversations demo_data creates.
const URLS = {
  "Welcome to the new forum!": "/topic/1-welcome-to-the-new-forum/",
  "Saturday night flight: coastal patrol": "/topic/2-saturday-night-flight-coastal-patrol/",
  "What got you into flying?": "/topic/4-what-got-you-into-flying/",
  "Best budget joystick in 2026?": "/topic/6-best-budget-joystick-in-2026/",
  "Favorite virtual airfields": "/topic/10-favorite-virtual-airfields/",
  "Plans for the anniversary event": "/topic/16-plans-for-the-anniversary-event/",
  "Next group flight: pick a night": "/topic/17-next-group-flight-pick-a-night/",
  "Saturday's flight": "/messages/1/"
};
async function link(p, text) {
  for (const k in URLS) if (k.includes(text)) return URLS[k];
  return p.evaluate((t) => { const a = [...document.querySelectorAll('a')].find(a => a.textContent.includes(t) || a.href.includes(t)); return a.href.replace(location.origin, ''); }, text);
}
async function shot(p, name, url, opts = {}) {
  if (url) await p.goto(B + url, { waitUntil: 'networkidle' });
  await p.waitForTimeout(opts.wait || 600);
  if (opts.before) await opts.before(p);
  const path = `${OUT}/${name}.png`;
  if (opts.el) await (await p.$(opts.el)).screenshot({ path });
  else if (opts.clip) await p.screenshot({ path, clip: opts.clip });
  else await p.screenshot({ path, fullPage: !!opts.full });
  console.log(name);
}
(async () => {
  const b = await chromium.launch();
  const vp = { viewport: { width: 1280, height: 860 }, deviceScaleFactor: 1 };
  const only = process.argv[3];
  const run = (n) => !only || only.split(',').includes(n);

  const ctx = await b.newContext(vp);
  const p = await login(ctx, 'Bluebird');
  await theme(p, '');
  if (run('core')) {
    await shot(p, 'forum-index', '/', { full: true });
    await shot(p, 'topic', await link(p, 'Saturday night flight: coastal'), { full: true });
    await shot(p, 'reaction-picker', null, { before: async (q) => { await q.click('details.react-picker summary'); } });
    await shot(p, 'messages-inbox', '/messages/');
    await shot(p, 'messages-conversation', await link(p, "Saturday's flight"));
    await shot(p, 'followed-topics', '/followed/');
    await shot(p, 'gallery', '/gallery/', { full: true });
    await shot(p, 'gallery-image', await link(p, '/image/'));
    await shot(p, 'gallery-viewer', null, { before: async (q) => { await q.click('a[data-viewer]'); await q.waitForTimeout(700); } });
    await shot(p, 'downloads', '/files/', { full: true });
    await shot(p, 'downloads-file', await link(p, '/file/'), { full: true });
    await shot(p, 'calendar', '/calendar/', { full: true });
    await shot(p, 'profile', await link(p, '/members/'));
    await shot(p, 'welcome-page', '/pages/');
  }
  if (run('themes')) {
    for (const [key, name] of [['', 'classic'], ['warbird', 'warbird'], ['barnstormer', 'barnstormer'], ['coldwar', 'coldwar'], ['flightops', 'flightops']]) {
      await theme(p, key); await shot(p, 'theme-' + name, '/');
    }
    await theme(p, '');
  }
  if (run('toast')) {
    const k = await b.newContext(vp); const kp = await login(k, 'Kestrel');
    await p.goto(B + '/', { waitUntil: 'networkidle' }); await p.waitForTimeout(1500);
    await kp.goto(B + '/');
    await kp.goto(B + await link(kp, 'Best budget joystick'));
    await kp.evaluate(() => { document.querySelectorAll('details.react-picker')[0].open = true; });
    await kp.click('details.react-picker[open] button >> nth=1');
    await p.waitForTimeout(1500);
    await shot(p, 'reaction-toast', null);
    await k.close();
  }
  if (run('member')) {
    const topic = URLS['Next group flight: pick a night'];
    // Chatbox with its smiley row opened.
    await shot(p, 'chat-smileys', '/', { el: '#chatbox', before: async (q) => { await q.click('.chat-smiley-toggle'); await q.waitForTimeout(400); } });
    // The notification bell's menu, and the full list.
    await shot(p, 'notifications-bell', '/', { before: async (q) => { await q.click('.bell-link'); await q.waitForTimeout(800); } });
    await shot(p, 'notifications', '/notifications/');
    // A poll waiting for a vote, and the unread-content list.
    await shot(p, 'poll-vote', topic, { el: '.box.poll' });
    await shot(p, 'unread-content', '/unread/');
    // A quoted reply, then two posts picked for a multi-quote.
    await shot(p, 'quote-multiquote', URLS['Best budget joystick in 2026?'], { before: async (q) => {
      const picks = await q.$$('button.multiquote'); await picks[1].click(); await picks[2].click();
      await q.evaluate(() => document.querySelector('blockquote').scrollIntoView({ block: 'center' }));
      await q.waitForTimeout(300);
    } });
    // A picture attached to a reply in the editor (one of the sample gallery's), and the @mention picker.
    await p.goto(B + '/gallery/'); await p.goto(B + await link(p, '/image/'));
    const picture = await (await p.request.get(await p.$eval('a[data-viewer] img, .gallery-image img, main img', (i) => i.src))).body();
    await shot(p, 'post-upload', topic, { el: '#reply', before: async (q) => {
      await q.click('.ql-editor'); await q.keyboard.type('Here is my setup for Saturday: ');
      const [chooser] = await Promise.all([q.waitForEvent('filechooser'), q.click('button.ql-attach')]);
      await chooser.setFiles({ name: 'sunset.jpg', mimeType: 'image/jpeg', buffer: picture });
      await q.waitForTimeout(2000);
    } });
    await shot(p, 'mention-picker', topic, { el: '#reply', before: async (q) => {
      await q.click('.ql-editor'); await q.keyboard.type('Count me in, @Sky'); await q.waitForTimeout(1200);
    } });
    // Reporting a post.
    await shot(p, 'report-dialog', URLS['Favorite virtual airfields'], { before: async (q) => {
      await q.click('a[data-report] >> nth=1'); await q.waitForTimeout(600);
    } });
    // Members page and name lookup in a new message.
    await shot(p, 'members', '/members/?sort=-posts');
    await shot(p, 'message-lookup', '/messages/new/', { before: async (q) => {
      await q.click('input[data-member-lookup]'); await q.keyboard.type('Kestrel, Sky'); await q.waitForTimeout(1200);
    } });
    await shot(p, 'passkeys', '/settings/passkeys/');
    // ranks-reputation.png and reputation-crown.png are put together by hand (see getting-started.md).
  }
  if (run('mod')) {
    const m = await b.newContext(vp); const mp = await login(m, 'Nightjar');
    await shot(mp, 'downloads-queue', '/files/approval-queue/');
    await shot(mp, 'report-queue', '/reports/');
    await shot(mp, 'report-detail', '/reports/1/', { full: true });
    await shot(mp, 'poll-results', URLS['Next group flight: pick a night'], { el: '.box.poll' });
    await shot(mp, 'split-posts', URLS['Saturday night flight: coastal patrol'], { before: async (q) => {
      const boxes = await q.$$('input[data-select-post]'); await boxes[1].check(); await boxes[2].check();
      await q.waitForTimeout(400);
    } });
    await m.close();
  }
  if (run('admin')) {
    const a = await b.newContext(vp); const ap = await login(a, 'Kestrel');
    await theme(ap, 'flightops');
    await shot(ap, 'admin-index', '/admin/', { full: true });
    await theme(ap, '');
    await shot(ap, 'admin-classic', '/admin/');
    await shot(ap, 'admin-optional-sections', '/admin/addons/addon/');
    await shot(ap, 'admin-downloads-delivery', '/admin/addons/addon/2/change/', { full: true, before: async (q) => { const b = await q.$('button:has-text("Check now")'); if (b) { await b.click(); await q.waitForTimeout(2500); } } });
    await shot(ap, 'admin-member-group', '/admin/accounts/membergroup/3/change/', { full: true });
    await shot(ap, 'admin-forum', '/admin/forums/forum/3/change/', { full: true });
    await shot(ap, 'admin-site-settings', '/admin/pages/sitesettings/1/change/', { full: true });
    await shot(ap, 'admin-rank-themes', '/admin/accounts/rankset/');
    await a.close();
  }
  if (run('donations')) {
    const d = await b.newContext(vp); const dp = await login(d, 'Kestrel');
    await shot(dp, 'donations', '/donations/', { full: true });
    // A virtual passkey stands in for Windows Hello or Touch ID.
    const cdp = await d.newCDPSession(dp);
    await cdp.send('WebAuthn.enable');
    await cdp.send('WebAuthn.addVirtualAuthenticator', { options: { protocol: 'ctap2', transport: 'internal', hasResidentKey: true, hasUserVerification: true, isUserVerified: true } });
    const out = require('child_process').execSync((process.env.PYTHON || 'python') + ' manage.py donation_enroll Kestrel').toString();
    const code = out.trim().split(/\s+/).pop();
    await shot(dp, 'donation-access', '/donations/access/');
    await dp.fill('#enrollment-code', code);
    await dp.click('#passkey-register button[type=submit]');
    await dp.waitForTimeout(2500);
    await dp.goto(B + '/donations/access/');
    await dp.click('#passkey-verify');
    await dp.waitForTimeout(2500);
    await shot(dp, 'donation-settings', '/donations/admin/settings/', { full: true });
    await shot(dp, 'donation-targets', '/donations/admin/campaigns/', { full: true });
    await d.close();
  }
  if (run('phone')) {
    const ph = await b.newContext({ ...devices['iPhone 13'] }); const pp = await login(ph, 'Bluebird');
    await shot(pp, 'phone-index', '/');
    await shot(pp, 'phone-topic', await link(pp, 'What got you into flying'));
    await ph.close();
  }
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
