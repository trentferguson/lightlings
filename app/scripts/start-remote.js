// Starts Metro advertising the API host from .env.local (e.g. the PC's Tailscale IP)
// instead of the LAN IP, so Expo Go can load the app from anywhere on the tailnet.
// Usage: npm run start:remote [-- --clear]
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');

const envFile = path.join(__dirname, '..', '.env.local');
const match = fs.existsSync(envFile)
  ? fs.readFileSync(envFile, 'utf8').match(/^EXPO_PUBLIC_API_URL=(.+)$/m)
  : null;
if (!match) {
  console.error('EXPO_PUBLIC_API_URL not found in app/.env.local');
  process.exit(1);
}
const host = new URL(match[1].trim()).hostname;
console.log(`Metro will advertise ${host}`);

const child = spawn('npx', ['expo', 'start', ...process.argv.slice(2)], {
  stdio: 'inherit',
  shell: true,
  env: { ...process.env, REACT_NATIVE_PACKAGER_HOSTNAME: host },
});
child.on('exit', (code) => process.exit(code ?? 0));
