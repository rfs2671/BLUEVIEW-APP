const path = require('path');
const { getDefaultConfig } = require('expo/metro-config');
const config = getDefaultConfig(__dirname);

// The pdf.js dist files ship as `.txt` (assets/pdfjs/*.txt) so Metro copies
// them as ASSETS instead of trying to bundle them as source — `.js` would be
// treated as a module. They are renamed back to `.js` when staged on disk at
// runtime by src/utils/pdfjsViewer.js. `.html` is already an asset extension
// by default; `.txt` is not.
if (!config.resolver.assetExts.includes('txt')) {
  config.resolver.assetExts.push('txt');
}

// ONE COPY OF THE ERROR REPORTER'S CORE, NOT SIX. npm nests an identical @sentry/core under each @sentry package
// (six copies of 8.55.2 in package-lock.json, about 1 MB of the web bundle). They all resolve to the copy
// @sentry/react itself uses, and only while every copy is the same version: a mismatch switches this off.
const sentryCoreOf = (from) => {
  try {
    const at = require.resolve('@sentry/core/package.json', { paths: [path.dirname(require.resolve(`${from}/package.json`))] });
    return require(at).version;
  } catch (_e) { return null; }
};
const SENTRY = ['@sentry/react', '@sentry/browser', '@sentry-internal/browser-utils', '@sentry-internal/feedback',
  '@sentry-internal/replay', '@sentry-internal/replay-canvas'];
const sentryVersions = new Set(SENTRY.map(sentryCoreOf));
const oneSentryCore = sentryVersions.size === 1 && !sentryVersions.has(null)
  ? require.resolve('@sentry/react/package.json') : null;

config.resolver.resolveRequest = (context, moduleName, platform) => {
  if (oneSentryCore && moduleName === '@sentry/core' && /[\\/]@sentry(-internal)?[\\/]/.test(context.originModulePath)) {
    return context.resolveRequest({ ...context, originModulePath: oneSentryCore }, moduleName, platform);
  }
  // The WatermelonDB web exclusion that lived here is gone with the
  // package: it kept Watermelon's native shim out of the WEB bundle, and
  // with no dependency the branch can never be true.
  return context.resolveRequest(context, moduleName, platform);
};

module.exports = config;
