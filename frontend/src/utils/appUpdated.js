/**
 * WAS THE APP UPDATED WHILE THIS PAGE WAS OPEN? A page left open over a release still asks for the parts of the old one, and they are
 * gone: "Check the internet" is then the wrong advice, and trying again never helps. The server's front page names the app it has now;
 * this page knows the one it runs. False when there is no answer, or one that names no app: then it is the internet.
 */
const APP = /\/_expo\/static\/js\/web\/[^"'\s?]+\.js/;
const WAIT_MS = 6000;       // a dead line gives no answer at all

export async function appWasUpdated() {
  try {
    const mine = [...document.querySelectorAll('script[src]')].map((s) => (String(s.src).match(APP) || [])[0]).filter(Boolean);
    if (!mine.length) return false;
    const ask = fetch(`${window.location.origin}/`, { cache: 'no-store' }).then((r) => (r.ok ? r.text() : ''));
    const html = await Promise.race([ask, new Promise((done) => { setTimeout(() => done(''), WAIT_MS); })]);
    return APP.test(html) && !mine.some((m) => html.includes(m));
  } catch (_e) {
    return false;
  }
}
