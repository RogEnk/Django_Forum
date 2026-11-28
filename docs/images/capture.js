// Takes the screenshots in docs/images from a forum filled by `manage.py demo_data`.
//
//   python manage.py migrate && python manage.py demo_data
//   python manage.py runserver            # in another terminal
//   NODE_PATH=$(npm root -g) node docs/images/capture.js docs/images [core,themes,toast,mod,admin,phone]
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
  await p.goto(B + '/'); await p.selectOption('#theme-select', key);
  await Promise.all([p.waitForNavigation(), p.click('.theme-picker button')]);
}
// Addresses of the sample topics and conversations demo_data creates.
const URLS = {
  "Welcome to the new forum!": "/topic/1-welcome-to-the-new-forum/",
  "Plans for the anniversary event": "/topic/8-plans-for-the-anniversary-event/",
  "Can't hear anyone on the voice server": "/topic/7-cant-hear-anyone-on-the-voice-server/",
  "Best budget joystick in 2026?": "/topic/6-best-budget-joystick-in-2026/",
  "Post a picture of your desk setup": "/topic/5-post-a-picture-of-your-desk-setup/",
  "What got you into flying?": "/topic/4-what-got-you-into-flying/",
  "Route ideas for next month": "/topic/3-route-ideas-for-next-month/",
  "Saturday night flight: coastal patrol": "/topic/2-saturday-night-flight-coastal-patrol/",
  "Joystick question": "/messages/3/",
  "Anniversary ideas": "/messages/2/",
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
  if (run('mod')) {
    const m = await b.newContext(vp); const mp = await login(m, 'Nightjar');
    await shot(mp, 'downloads-queue', '/files/approval-queue/');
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
    await a.close();
  }
  if (run('phone')) {
    const ph = await b.newContext({ ...devices['iPhone 13'] }); const pp = await login(ph, 'Bluebird');
    await shot(pp, 'phone-index', '/');
    await shot(pp, 'phone-topic', await link(pp, 'What got you into flying'));
    await ph.close();
  }
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
