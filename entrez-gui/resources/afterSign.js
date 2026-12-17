/* global module, process, require */
/**
 * electron-builder afterSign hook (macOS notarization).
 *
 * Local unsigned builds: this hook is a no-op unless notarization is explicitly requested.
 *
 * To request notarization (CI/macOS only), set:
 *   NOTARIZE=1                       - explicit opt-in (required)
 *   APPLE_ID                         - Apple ID email
 *   APPLE_APP_SPECIFIC_PASSWORD      - app-specific password
 *   APPLE_TEAM_ID                    - Apple Developer Team ID
 *
 * When NOTARIZE=1 is set, missing credentials or missing @electron/notarize cause a
 * clear failure (fail only when notarization is explicitly requested).
 * When NOTARIZE is not set, this hook returns without error.
 */
module.exports = async function afterSign(context) {
  const notarizeRequested = process.env.NOTARIZE === '1' || process.env.NOTARIZE === 'true';
  if (!notarizeRequested) {
    return;
  }

  if (context.electronPlatformName !== 'darwin') {
    return;
  }

  const appleId = process.env.APPLE_ID;
  const appleIdPassword = process.env.APPLE_APP_SPECIFIC_PASSWORD;
  const teamId = process.env.APPLE_TEAM_ID;
  if (!appleId || !appleIdPassword || !teamId) {
    throw new Error(
      'Notarization requested (NOTARIZE=1) but missing APPLE_ID, APPLE_APP_SPECIFIC_PASSWORD, or APPLE_TEAM_ID.'
    );
  }

  let notarize;
  try {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    ({ notarize } = require('@electron/notarize'));
  } catch (err) {
    const msg = err && err.message ? err.message : String(err);
    throw new Error(
      `Notarization requested (NOTARIZE=1) but @electron/notarize is not available: ${msg}`
    );
  }

  const appName = context.packager.appInfo.productFilename;
  const appPath = `${context.appOutDir}/${appName}.app`;
  await notarize({
    appPath,
    appleId,
    appleIdPassword,
    teamId,
  });
};
