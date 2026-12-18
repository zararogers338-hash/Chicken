'use strict';
const vscode = require('vscode');
const path = require('path');
const {start, guest, host, Framed} = require('./bridge');
const completionKind = {2:'Method',3:'Function',5:'Field',6:'Variable',9:'Module',12:'Value',
    13:'Enum',14:'Keyword',20:'EnumMember',22:'Struct',25:'TypeParameter'};
const selector = {language:'kun', scheme:'file'};
const config = () => vscode.workspace.getConfiguration('kun');
const eligible = d => d.languageId === 'kun' && d.uri.scheme === 'file';
const info = d => ({uri: vscode.Uri.file(guest(d.fileName)).toString(), version:d.version});
const toUri = uri => vscode.Uri.file(host(vscode.Uri.parse(uri).path));
const position = p => ({line:p.line, character:p.character});
const range = r => new vscode.Range(r.start.line, r.start.character, r.end.line, r.end.character);
const folder = file => vscode.workspace.getWorkspaceFolder(vscode.Uri.file(file))?.uri.fsPath || path.dirname(file);

class LanguageClient {
    constructor(output, diagnostics) {
        this.diagnostics = diagnostics;
        this.pending = new Map();
        this.versions = new Map();
        this.seq = 0;
        this.wire = new Framed(start(config(), ['lsp', '--stdio']), msg => this.receive(msg), why => {
            for (const p of this.pending.values()) p.reject(Error(why));
            this.pending.clear();
            if (!this.disposed) output.appendLine('Kun LSP · ' + why);
        }, line => output.appendLine(line));
        this.ready = this.request('initialize', {processId:null, rootUri:null, capabilities:{},
            initializationOptions:{diagnostics:config().get('liveDiagnostics',true)}})
            .then(() => this.notify('initialized', {}));
    }
    receive(msg) {
        if (msg.method === 'textDocument/publishDiagnostics') {
            const p = msg.params;
            if (p.version !== undefined && this.versions.get(p.uri) !== p.version) return;
            this.diagnostics.set(toUri(p.uri), p.diagnostics.map(d => {
                const problem = new vscode.Diagnostic(range(d.range), d.message, vscode.DiagnosticSeverity.Error);
                problem.source = d.source;
                problem.code = d.code;
                return problem;
            }));
        } else if (this.pending.has(msg.id)) {
            const p = this.pending.get(msg.id);
            this.pending.delete(msg.id);
            if (msg.error) p.reject(Error(msg.error.message));
            else p.resolve(msg.result);
        }
    }
    request(method, params) {
        const id = ++this.seq;
        return new Promise((resolve,reject) => {
            if (!this.wire.send({jsonrpc:'2.0',id,method,params}))
                return reject(Error('Kun 语言服务没有运行，请检查 Python 3 和 WSL2 配置。'));
            this.pending.set(id,{resolve,reject});
        });
    }
    notify(method, params) { this.wire.send({jsonrpc:'2.0',method,params}); }
    sync(d, closing=false) {
        const item = info(d);
        if (closing) {
            if (this.versions.delete(item.uri)) this.notify('textDocument/didClose',{textDocument:item});
            return;
        }
        const previous = this.versions.get(item.uri);
        if (previous === d.version) return;
        this.versions.set(item.uri,d.version);
        if (previous === undefined) {
            this.notify('textDocument/didOpen',{textDocument:{...item,text:d.getText(),languageId:'kun'}});
        } else {
            this.notify('textDocument/didChange',{textDocument:item,contentChanges:[{text:d.getText()}]});
        }
    }
    async ask(task,d,p) {
        await this.ready;
        if (d.isClosed) return null;
        this.sync(d);
        const version = d.version;
        const result = await this.request('textDocument/'+task,{textDocument:info(d),
            ...(p ? {position:position(p)} : {}), ...(task==='formatting' ? {options:{tabSize:4,insertSpaces:true}} : {})});
        return version === d.version ? result : null;
    }
    dispose() {
        this.disposed = true;
        this.request('shutdown',null).catch(()=>{}).finally(()=>{
            this.notify('exit',{});
            this.wire.dispose();
        });
    }
}

class Adapter {
    constructor(output) {
        this.event = new vscode.EventEmitter();
        this.onDidSendMessage = this.event.event;
        this.wire = new Framed(start(config(), ['debug','--dap']), msg => {
            if (msg.event === 'terminated') this.terminated = true;
            for (const frame of msg.body?.stackFrames || []) this.translate(frame.source,host);
            for (const b of msg.body?.breakpoints || []) this.translate(b.source,host);
            for (const s of msg.body?.sources || []) this.translate(s,host);
            this.translate(msg.body?.source,host);
            this.translate(msg.body?.breakpoint?.source,host);
            this.event.fire(msg);
        }, why => {
            if (!this.terminated && !this.disposed) {
                output.appendLine('Kun DAP · '+why);
                this.event.fire({type:'event',seq:0,event:'terminated'});
            }
        }, line => output.appendLine(line));
    }
    translate(source,fn) { if (source?.path) source.path = fn(source.path); }
    handleMessage(message) {
        const msg = JSON.parse(JSON.stringify(message));
        const a = msg.arguments || {};
        if (msg.command === 'launch') {
            for (const key of ['program','cwd','stdin']) if (a[key]) a[key] = guest(a[key]);
        }
        this.translate(a.source,guest);
        this.wire.send(msg);
    }
    dispose() { this.disposed=true; this.wire.dispose(); this.event.dispose(); }
}

function activate(context) {
    const track = (...items) => context.subscriptions.push(...items);
    const output = vscode.window.createOutputChannel('Kun · 坤语言');
    const diagnostics = vscode.languages.createDiagnosticCollection('kun');
    track(output,diagnostics);
    let service, running;
    const client = () => {
        if (!service || service.wire.done) {
            service = new LanguageClient(output,diagnostics);
            track(service);
        }
        return service;
    };
    const fail = e => { output.appendLine(String(e)); vscode.window.showErrorMessage('Kun · '+e.message); };
    const sync = async (d,closed=false) => {
        if (!eligible(d)) return;
        try {
            const c = client();
            await c.ready;
            if (!d.isClosed || closed) c.sync(d,closed);
        } catch (e) { fail(e); }
    };
    track(vscode.workspace.onDidOpenTextDocument(d=>sync(d)),
        vscode.workspace.onDidChangeTextDocument(e=>sync(e.document)),
        vscode.workspace.onDidCloseTextDocument(d=>sync(d,true)),
        vscode.workspace.onDidSaveTextDocument(async d=>{
            if (!eligible(d)) return;
            try {
                const c=client(); await c.ready;
                c.sync(d); c.notify('textDocument/didSave',{textDocument:info(d)});
            } catch(e) { fail(e); }
        }));
    for (const doc of vscode.workspace.textDocuments) sync(doc);

    function symbol(s) {
        const out = new vscode.DocumentSymbol(s.name,s.detail||'',s.kind-1,range(s.range),range(s.selectionRange));
        out.children = (s.children||[]).map(symbol);
        return out;
    }
    track(vscode.languages.registerCompletionItemProvider(selector,{
        async provideCompletionItems(d,p) {
            const items = await client().ask('completion',d,p);
            return (items || []).map(s=>{
                const item = new vscode.CompletionItem(s.label,vscode.CompletionItemKind[completionKind[s.kind]]);
                item.detail = s.detail;
                item.insertText = s.textEdit?.newText || s.insertText || s.label;
                if (s.textEdit) item.range = range(s.textEdit.range);
                return item;
            });
        }
    },'.'),vscode.languages.registerHoverProvider(selector,{
        async provideHover(d,p) {
            const item = await client().ask('hover',d,p);
            if (item) return new vscode.Hover(new vscode.MarkdownString(item.contents.value),range(item.range));
        }
    }),vscode.languages.registerDefinitionProvider(selector,{
        async provideDefinition(d,p) {
            const item = await client().ask('definition',d,p);
            if (item) return new vscode.Location(toUri(item.uri),range(item.range));
        }
    }),vscode.languages.registerDocumentSymbolProvider(selector,{
        async provideDocumentSymbols(d) {
            return (await client().ask('documentSymbol',d)||[]).map(symbol);
        }
    }),vscode.languages.registerDocumentFormattingEditProvider(selector,{
        async provideDocumentFormattingEdits(d) {
            try { return (await client().ask('formatting',d)||[]).map(e => vscode.TextEdit.replace(range(e.range),e.newText)); }
            catch(e) { fail(e); return []; }
        }
    }));

    const active = async () => {
        const d = vscode.window.activeTextEditor?.document;
        if (!d || !eligible(d)) throw Error('请先打开一个 .kun 文件。');
        if (d.isDirty && !await d.save()) throw Error('当前文件尚未保存。');
        return d.fileName;
    };
    const command = (name,fn) => track(vscode.commands.registerCommand('kun.'+name,async ()=>{
        try { return await fn(); } catch (e) { fail(e); }
    }));
    const invoke = async action => {
        if (running) throw Error('请先停止当前任务。');
        const program = await active();
        output.clear(); output.show(true);
        output.appendLine('kun '+action+' '+program);
        const proc = start(config(),['editor-process',action,guest(program)],folder(program));
        running=proc;
        vscode.commands.executeCommand('setContext','kun.running',true);
        proc.stdout.setEncoding('utf8').on('data',s=>output.append(s));
        proc.stderr.on('data',s=>{
            const line=s.toString(s.includes(0)?'utf16le':'utf8');
            if (!(line.startsWith('wsl:') && line.includes('localhost'))) output.append(line);
        });
        proc.stdin.on('error',()=>{});
        proc.on('error',fail);
        proc.on('close',c=>{
            output.appendLine('\nKun · '+(c===null?'已停止':'退出码 '+c));
            if (running===proc) {
                running=undefined;
                vscode.commands.executeCommand('setContext','kun.running',false);
            }
        });
    };
    command('run',()=>invoke('run'));
    command('check',()=>invoke('check'));
    command('stop',()=>running?.stdin.end());
    track({dispose(){running?.stdin.end();}});
    const launch = file => ({type:'kun',name:'Kun · '+path.basename(file),
        request:'launch',program:file,cwd:folder(file),stopOnEntry:true});
    command('debug',async ()=>{
        const file = await active();
        return vscode.debug.startDebugging(vscode.workspace.getWorkspaceFolder(vscode.Uri.file(file)),launch(file));
    });
    track(vscode.debug.registerDebugConfigurationProvider('kun',{
        async resolveDebugConfiguration(workspace,cfg) {
            if (!cfg.program) return {...launch(await active()),...cfg};
            return cfg;
        },
        resolveDebugConfigurationWithSubstitutedVariables(workspace,cfg) {
            if (!cfg.program) return;
            cfg.program=path.resolve(workspace?.uri.fsPath || process.cwd(),cfg.program);
            cfg.cwd=cfg.cwd ? path.resolve(workspace?.uri.fsPath || path.dirname(cfg.program),cfg.cwd) : folder(cfg.program);
            if (cfg.stdin) cfg.stdin=path.resolve(cfg.cwd,cfg.stdin);
            return cfg;
        }
    }),vscode.debug.registerDebugAdapterDescriptorFactory('kun',{
        createDebugAdapterDescriptor(){ return new vscode.DebugAdapterInlineImplementation(new Adapter(output)); }
    }));
}
module.exports = {activate};
