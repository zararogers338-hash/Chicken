'use strict';
const fs=require('fs');
let text='';
for(let i=1;i<=100000;++i){
    text+=i+' '+(i+1)+'\n';
    if(text.length>=8192){fs.writeSync(1,text); text='';}
}
if(text.length)fs.writeSync(1,text);
