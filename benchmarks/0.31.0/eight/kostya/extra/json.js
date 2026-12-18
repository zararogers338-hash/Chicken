'use strict';
const items=JSON.parse(require('fs').readFileSync('coords.json','utf8')).coordinates;
const n=items.length;
let x=0,y=0,z=0;
for (const row of items) {
    x+=row.x; y+=row.y; z+=row.z;
}
console.log(n);
console.log(x/n);
console.log(y/n);
console.log(z/n);
