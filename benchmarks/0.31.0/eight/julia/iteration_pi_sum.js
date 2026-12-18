// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
'use strict';
function q(a,b) {return Math.trunc(a/b)}
function println(a) {console.log(a)}
const input = require('fs').readFileSync(0); let off=0; function read(){return input[off++]}
// Fold every pass into a checksum to make all 5 million terms observable.
function main() {
    let i = 0;
    let k = 0;
    let n = 0;
    let total = 0.0;
    let value = 0.0;
    while (i < 500) {
        n = Math.trunc(read())*100;
        value = 0.0;
        k = 1;
        while (k <= n) {
            value = value + 1.0/Number(k*k);
            k = k+1;
        }
        total = total + value;
        i = i+1;
    }
    println(value);
    println(total);
}
main();
