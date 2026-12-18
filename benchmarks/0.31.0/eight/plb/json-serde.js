const n=Number(process.argv[2]),s=require("node:fs").readFileSync("sample.json","utf8");
function emit(){process.stdout.write(JSON.stringify(JSON.parse(s)));}
emit();process.stdout.write("\n[");
for(let i=0;i<n;i++){if(i)process.stdout.write(",");emit();}
process.stdout.write("]\n");
