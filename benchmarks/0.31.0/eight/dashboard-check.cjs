const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert')
const source=fs.readFileSync("report.html","utf8").split("<script>")[1].split("</script>")[0]
let els={},document={getElementById(k){return els[k]??={value:'',textContent:'',scrollIntoView(){}}},querySelectorAll(){return []}}
let ctx=vm.createContext({document})
function run(s){return vm.runInContext(s,ctx,{timeout:2000})}
run(source)
const results=JSON.parse(fs.readFileSync('results.json','utf8'))
for(let [id,data] of Object.entries(results)){
 run("choose('"+id+"')")
 assert.equal(els.rows.innerHTML.split('<tr>').length-1,data.rows.length)
 assert(!/NaN|undefined/.test(els.rows.innerHTML),id)
 for(const m of els.rows.innerHTML.matchAll(/href="([^"]+)"/g))if(!m[1].startsWith('https:'))assert(fs.existsSync(m[1]),m[1])
}
const all=Object.values(results).flatMap(v=>v.rows);
for(const [m,n] of [['',81],['wide',all.filter(x=>x.kun_ms<=x.v8_ms*.95).length],['repeatable',all.filter(x=>x.rounds>1&&x.kun_ms<x.v8_ms).length],['near',all.filter(x=>Math.abs(x.kun_ms/x.v8_ms-1)<.05).length],['win',all.filter(x=>x.kun_ms<x.v8_ms).length],['loss',all.filter(x=>x.kun_ms>x.v8_ms).length],['one',4],['last',31],['rest',all.filter(x=>x.last_regression&&x.controlled_factor<1).length],['better',all.filter(x=>x.last_regression&&x.controlled_factor>1).length],['watch',8],['adapt',40],['c',all.filter(x=>x.kun_ms<x.c_ms).length],['regress',all.filter(x=>x.kun_ms>x.previous_ms).length]]){
 run("choose('');$('filter').value='"+m+"';$('sort').value='best';view()")
 assert.equal(els.rows.innerHTML.split('<tr>').length-1,n)
}
run("choose('');$('q').value='canada 15';view()");assert.equal(els.rows.innerHTML.split('<tr>').length-1,1)
console.log('PASS: offline report script, 8 views, all row links, filters, sorting and search')

for(const [id,n] of [['builds',6],['selfbuild',4],['nativesamples',6]]) {
 assert.equal(els[id].innerHTML.split('<tr>').length-2,n)
 assert(!/undefined|NaN/.test(els[id].innerHTML))
}
