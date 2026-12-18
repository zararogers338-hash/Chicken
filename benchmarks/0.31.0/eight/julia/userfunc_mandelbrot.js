// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
'use strict';
function q(a,b) {return Math.trunc(a/b)}
function println(a) {console.log(a)}
const input = require('fs').readFileSync(0); let off=0; function read(){return input[off++]}
function mand(x, y, cap) {
    let re = x;
    let im = y;
    let steps = 0;
    let tmp = 0.0;
    while (steps < cap) {
        if (re*re+im*im > 4.0) {
            return steps;
        }
        tmp = re*re-im*im+x;
        im = re*im+im*re+y;
        re = tmp;
        steps = steps+1;
    }
    return steps;
}
function main() {
    let t = 0;
    let cap = 0;
    let total = 0;
    let x = 0;
    let y = 0;
    let a = new Int32Array(546);
    while (t < 1000) {
        cap = Math.trunc(read());
        x = 0;
        while (x < 26) {
            y = 0;
            while (y < 21) {
                a[x*21+y] = mand(-2.0+Number(x)*0.1,-1.0+Number(y)*0.1,cap);
                y = y+1;
            }
            x = x+1;
        }
        x = 0;
        while (x < 546) {
            total = total+a[x];
            x = x+1;
        }
        t = t+1;
    }
    println(total);
}
main();
