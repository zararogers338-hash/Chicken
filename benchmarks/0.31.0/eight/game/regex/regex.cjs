const fs=require("node:fs");
let data=fs.readFileSync(process.argv[2],"latin1");
const raw=data.length;
data=data.replace(/>.*\n|\n/g,"");
const clean=data.length;
for(const pattern of [
  "agggtaaa|tttaccct",
  "[cgt]gggtaaa|tttaccc[acg]",
  "a[act]ggtaaa|tttacc[agt]t",
  "ag[act]gtaaa|tttac[agt]ct",
  "agg[act]taaa|ttta[agt]cct",
  "aggg[acg]aaa|ttt[cgt]ccct",
  "agggt[cgt]aa|tt[acg]accct",
  "agggta[cgt]a|t[acg]taccct",
  "agggtaa[cgt]|[acg]ttaccct"
]) {
  const result=data.match(new RegExp(pattern,'g'));
  console.log(pattern,result?result.length:0);
}
data=data.replace(/tHa[Nt]/g,"<4>").replace(/aND|caN|Ha[DS]|WaS/g,"<3>")
  .replace(/a[NSt]|BY/g,"<2>").replace(/<[^>]*>/g,"|").replace(/\|[^|][^|]*\|/g,"-");
console.log();
console.log(raw);
console.log(clean);
console.log(data.length);
