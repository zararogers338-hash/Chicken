'use strict';
let n = require('fs').readFileSync(0)[0], total=0;
for (let i=0; i<100000; ++i) {
    n=(1664525*n+1013904223)>>>0;
    const decoded=parseInt(n.toString(16),16);
    if (n!==decoded) throw Error("roundtrip");
    total+=decoded;
}
console.log(total);
