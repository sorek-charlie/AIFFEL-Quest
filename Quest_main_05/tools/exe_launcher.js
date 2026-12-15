// 소렉스튜디오 실행 파일(SorexStudio.exe)의 시작 코드 — Node 단일 실행 파일(SEA)에 들어간다.
// exe 는 Node 런타임만 담고, 앱 코드는 exe 옆의 server.js · agent/ · public/ 을 그대로 읽는다.
//   SorexStudio.exe                로컬 모드로 서버를 켜고 브라우저를 연다
//   SorexStudio.exe --mode tunnel  공개 모드(가). --mode demo 도 같은 방식
//   SorexStudio.exe --no-open      브라우저를 열지 않는다
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const { createRequire } = require('node:module');
const { spawn } = require('node:child_process');

const exeDir = path.dirname(process.execPath);
const root = [exeDir, path.join(exeDir, '..'), process.cwd()].find(d => fs.existsSync(path.join(d, 'server.js')));
function stop(msg) { console.error('\n  ' + msg + '\n\n  (Enter 키를 누르면 닫힙니다)'); process.stdin.resume(); process.stdin.once('data', () => process.exit(1)); }

if (!root) stop('server.js 를 찾지 못했습니다. SorexStudio.exe 를 스튜디오웹앱 폴더 안에 두고 실행하세요.');
else {
  let port = Number(process.env.PORT) || 4545;
  try { port = Number(process.env.PORT) || JSON.parse(fs.readFileSync(path.join(root, 'data', 'settings.json'), 'utf8')).port || 4545; } catch { /* 기본 포트 */ }
  const url = `http://localhost:${port}`;
  const open = () => { if (!process.argv.includes('--no-open') && process.platform === 'win32') spawn('cmd', ['/c', 'start', '', url], { detached: true, stdio: 'ignore', windowsHide: true }).unref(); };
  // 이미 켜져 있으면 서버를 또 띄우지 않고 브라우저만 연다 (두 서버가 같은 기록 파일을 쓰면 안 된다)
  const probe = http.get({ host: '127.0.0.1', port, path: '/healthz', timeout: 1500 }, res => {
    res.resume();
    if (res.statusCode === 200) { console.log(`  이미 실행 중입니다 → ${url}`); open(); setTimeout(() => process.exit(0), 800); }
    else stop(`${port}번 포트를 다른 프로그램이 쓰고 있습니다.`);
  });
  probe.on('timeout', () => probe.destroy());
  probe.on('error', () => {
    process.chdir(root);
    process.on('exit', code => { if (code) console.error('\n  서버가 멈췄습니다. 위 메시지를 확인하세요.'); });
    createRequire(path.join(root, 'server.js'))('./server.js');
    setTimeout(open, 1500);
  });
}
