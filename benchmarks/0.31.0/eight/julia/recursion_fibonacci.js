// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
'use strict';
function q(a,b) {return Math.trunc(a/b)}
function println(a) {console.log(a)}
const input = require('fs').readFileSync(0); let off=0; function read(){return input[off++]}
// Each input supplies the recursion depth to a fresh evaluation.
function fib(n) {
    if (n < 2) {
        return n;
    }
    return fib(n-1) + fib(n-2);
}
function main() {
    let i = 0;
    let total = 0;
    while (i < 1000) {
        total = total+fib(Math.trunc(read()));
        i = i+1;
    }
    println(total);
}
main();
