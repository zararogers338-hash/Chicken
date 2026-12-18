'use strict';
const path = require('path');
const fs = require('fs');
const cp = require('child_process');
const windows = process.platform === 'win32';

function guest(p) {
    if (!windows) return p;
    const parts = /^([A-Za-z]):[\\/](.*)$/.exec(p);
    if (!parts) throw new Error('Kun 需要本地盘符路径。访问 Linux 文件请在 WSL 窗口打开项目。');
    return '/mnt/' + parts[1].toLowerCase() + '/' + parts[2].replace(/\\/g, '/');
}

function host(p) {
    if (!windows) return p;
    return p.replace(/^\/mnt\/([a-z])\//i, (_, d) => d.toUpperCase() + ':/').replace(/\//g, '\\');
}

function start(config, args, cwd) {
    const builtin = path.join(__dirname, 'runtime', 'bin', 'kun');
    const tool = config.get('executablePath') || builtin;
    const options = {cwd: cwd || __dirname, windowsHide: true, shell: false, stdio: 'pipe'};
    if (!path.isAbsolute(tool) || !fs.existsSync(tool)) {
        throw new Error('找不到 bin/kun。请安装完整 VSIX 或设置 kun.executablePath。');
    }
    if (!windows) {
        if (process.platform !== 'linux' || process.arch !== 'x64') {
            throw new Error('Kun 需要 Linux x86-64 或装有 WSL2 的 Windows。');
        }
        // A VSIX extractor may drop Unix executable bits. Only repair bundled
        // executables inside our own install, never a user-configured tool.
        if (tool === builtin) {
            for (const dir of ['bin', 'libexec', 'seed']) {
                const folder = path.join(__dirname, 'runtime', dir);
                for (const f of fs.readdirSync(folder, {withFileTypes:true})) {
                    if (!f.isFile() || f.name.endsWith('.awk')) continue;
                    const item = path.join(folder, f.name);
                    const mode = fs.statSync(item).mode;
                    if (!(mode & 0o100)) fs.chmodSync(item, mode | 0o100);
                }
            }
        }
        return cp.spawn(tool, args, options);
    }
    const distro = config.get('wslDistribution');
    const extra = distro ? ['--distribution', distro] : [];
    const wsl = path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'wsl.exe');
    return cp.spawn(wsl, [...extra, '--cd', guest(options.cwd), '--exec', '/bin/sh', guest(tool), ...args], options);
}

// LSP and DAP both frame UTF-8 JSON by byte length. Decode only complete
// messages, including when an incoming chunk ends inside a Chinese character.
class Framed {
    constructor(child, receive, closed, log) {
        this.child = child;
        this.buffer = Buffer.alloc(0);
        this.done = false;
        const end = reason => {
            if (this.done) return;
            this.done = true;
            closed(reason);
        };
        child.stdout.on('data', chunk => {
            this.buffer = Buffer.concat([this.buffer, chunk]);
            try {
                while (this.buffer.length) {
                    const sep = this.buffer.indexOf('\r\n\r\n');
                    if (sep < 0 && this.buffer.length < 8192) return;
                    const m = /^Content-Length:\s*(\d+)\s*$/im.exec(this.buffer.subarray(0,sep).toString('ascii'));
                    if (!m || sep < 0 || Number(m[1]) > 32 * 1024 * 1024) throw Error('无效的工具协议消息');
                    const endPos = sep + 4 + Number(m[1]);
                    if (this.buffer.length < endPos) return;
                    const message = JSON.parse(this.buffer.subarray(sep + 4, endPos).toString('utf8'));
                    this.buffer = this.buffer.subarray(endPos);
                    receive(message);
                }
            } catch (e) { end(e.message); child.kill(); }
        });
        child.stderr.on('data', chunk => {
            const line = chunk.toString(chunk.includes(0) ? 'utf16le' : 'utf8').trim();
            if (line) log(line);
        });
        child.once('error', e => end(e.message));
        child.stdin.on('error', e => end(e.message));
        child.once('close', c => end('工具退出，状态码 ' + c));
    }
    send(msg) {
        if (this.done || !this.child.stdin.writable) return false;
        const body = Buffer.from(JSON.stringify(msg));
        this.child.stdin.write(Buffer.concat([Buffer.from('Content-Length: ' + body.length + '\r\n\r\n'), body]));
        return true;
    }
    dispose() {
        if (!this.done) {
            this.child.stdin.end();
            const timer = setTimeout(() => { if (!this.done) this.child.kill(); }, 1500);
            timer.unref();
        }
    }
}

module.exports = {start, guest, host, Framed};
