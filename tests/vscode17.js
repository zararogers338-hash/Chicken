// Optional integration suite for an isolated desktop Extension Host.
// KUN_TEST_ROOT must name a scratch workspace with a copy of examples/add.kun.
const vscode = require('vscode');
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const root = process.env.KUN_TEST_ROOT;
const log = value => fs.appendFileSync(path.join(root,'result.log'), value + '\n');
const exec = (...args) => vscode.commands.executeCommand(...args);
const wait = ms => new Promise(r=>setTimeout(r,ms));
async function until(ready,label) {
    for (let i=0;i<180;i++) {
        const value=await ready();
        if (value) return value;
        await wait(100);
    }
    throw Error('timeout: '+label);
}

exports.run = async () => {
    const ext = vscode.extensions.getExtension('kun-local.kun-chicken');
    const file=path.join(root,'examples','add.kun');
    const scratch=path.join(root,'examples','编辑 测试.kun');
    const pos=(l,c)=>new vscode.Position(l,c);
    let tracker;
    let bp;
    try {
        log('VS Code '+vscode.version+' / Kun '+ext.packageJSON.version);
        await ext.activate();
        fs.writeFileSync(scratch,'import std.string\nfn main(){\n  println("🐔");string.try_int("42")\n}\n',{flag:'wx'});
        const d=await vscode.workspace.openTextDocument(scratch);
        const editor=await vscode.window.showTextDocument(d);
        assert.strictEqual(d.languageId,'kun');
        const completion=await exec('vscode.executeCompletionItemProvider',d.uri,pos(2,d.lineAt(2).text.indexOf('try_')+4));
        assert(completion.items.some(i=>i.label==='try_int'));
        const defs=await exec('vscode.executeDefinitionProvider',d.uri,pos(2,d.lineAt(2).text.indexOf('try_')+4));
        assert(defs.length && fs.existsSync((defs[0].uri||defs[0].targetUri).fsPath));
        const hover=await exec('vscode.executeHoverProvider',d.uri,pos(2,d.lineAt(2).text.indexOf('try_')+4));
        assert(hover.length);
        assert((await exec('vscode.executeDocumentSymbolProvider',d.uri)).length);
        log('PASS completion, hover, stdlib definition and outline with Unicode file path');
        const edits=await exec('vscode.executeFormatDocumentProvider',d.uri,{insertSpaces:true,tabSize:4});
        let formatted=d.getText();
        for (const e of edits.slice().sort((a,b)=>d.offsetAt(b.range.start)-d.offsetAt(a.range.start))) {
            formatted=formatted.slice(0,d.offsetAt(e.range.start))+e.newText+formatted.slice(d.offsetAt(e.range.end));
        }
        assert(formatted.includes('fn main() {'), formatted);
        const code='fn main() { println("鸡🐔"); println(absent) }\n';
        const replace=async text=>editor.edit(e=>e.replace(new vscode.Range(pos(0,0),d.positionAt(d.getText().length)),text));
        for (const [mod,method] of [['os','arg'],['fs','read_text'],['net','recv'],['task','join'],['json','parse'],['http','post'],['regex','capture'],['datetime','parse'],['db','prepare'],['async','sleep_ms'],['ffi','bind'],['dataset','sum_int'],['num','matmul'],['table','group_sum']]) {
            const line='fn main() { '+mod+'.';
            assert(await replace('import std.'+mod+'\n'+line+' }\n'));
            const choices=await exec('vscode.executeCompletionItemProvider',d.uri,pos(1,line.length));
            assert(choices.items.some(i=>i.label===method),mod);
        }
        log('PASS standard library, coroutine, FFI, dataset, numerical and table completions');
        assert(await replace(code));
        const issue=await until(()=>vscode.languages.getDiagnostics(d.uri).find(x=>x.code==='E0101'),'diagnostic');
        assert.strictEqual(issue.range.start.character,code.indexOf('absent'));
        assert(await replace('fn main() { println(42) }\n'));
        await until(()=>!vscode.languages.getDiagnostics(d.uri).length,'clear stale diagnostic');
        log('PASS formatter, compiler diagnostics, UTF16 positions and recovery');
        await d.save();
        const src=await vscode.workspace.openTextDocument(file);
        await vscode.window.showTextDocument(src);
        const msgs=[];
        tracker=vscode.debug.registerDebugAdapterTrackerFactory('kun',{
            createDebugAdapterTracker() { return {onDidSendMessage(m) {msgs.push(m);if (m.success===false) log(JSON.stringify(m));}}; }
        });
        bp=new vscode.SourceBreakpoint(new vscode.Location(src.uri,pos(6,0)));
        vscode.debug.addBreakpoints([bp]);
        assert(await vscode.debug.startDebugging(vscode.workspace.workspaceFolders[0],{
            type:'kun',name:'Kun VS Code test',request:'launch',program:file,cwd:root,stopOnEntry:true
        }));
        await until(()=>msgs.some(m=>m.event==='stopped'),'entry');
        const session=vscode.debug.activeDebugSession;
        const request=(command,args={})=>session.customRequest(command,{threadId:1,...args});
        const stack=async()=> (await request('stackTrace')).stackFrames;
        const top=(await stack())[0];
        assert.strictEqual(top.line,6);
        assert.strictEqual(path.resolve(top.source.path).toLowerCase(),path.resolve(file).toLowerCase());
        await request('stepIn');
        await until(()=>msgs.filter(m=>m.event==='stopped').length===2,'step in');
        const frames=await stack();
        assert.deepStrictEqual(frames.map(x=>x.line),[2,6]);
        const scopes=(await request('scopes',{frameId:frames[0].id})).scopes;
        const vars=(await request('variables',{variablesReference:scopes[0].variablesReference})).variables;
        assert(vars.some(v=>v.name==='a' && v.value==='20'));
        await request('stepOut');
        await until(()=>msgs.some(m=>m.event==='stopped' && m.body.reason==='breakpoint'),'breakpoint');
        assert.strictEqual((await request('evaluate',{frameId:1,expression:'answer'})).result,'42');
        await request('continue');
        await until(()=>msgs.some(m=>m.event==='terminated'),'terminated');
        assert(msgs.some(m=>m.event==='output' && m.body.output.includes('42')));
        log('PASS DAP launch, step in/out, breakpoint, local variables, stack, evaluate, output');
        log('ALL PASS');
    } catch(e) { log('FAIL '+e.stack); throw e; }
    finally {
        tracker?.dispose();
        if (bp) vscode.debug.removeBreakpoints([bp]);
        if (vscode.debug.activeDebugSession?.type==='kun') await vscode.debug.stopDebugging();
    }
};
