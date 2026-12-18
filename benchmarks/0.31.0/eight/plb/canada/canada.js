'use strict';
const fs=require('node:fs');
function once(){
    const document=JSON.parse(fs.readFileSync('canada.json','utf8'));
    fs.writeFileSync(1,JSON.stringify(document));
}
once();
fs.writeFileSync(1,'\n[');
for(let i=0;i<15;++i){
    if(i)fs.writeFileSync(1,',');
    once();
}
fs.writeFileSync(1,']\n');
