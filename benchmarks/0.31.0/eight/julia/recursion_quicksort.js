// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
'use strict';
function q(a,b) {return Math.trunc(a/b)}
function println(a) {console.log(a)}
const input = require('fs').readFileSync(0); let off=0; function read(){return input[off++]}
function sortpart(data, lower, upper) {
    let lo = lower;
    let i = lo;
    let j = upper;
    let pivot = 0.0;
    let swap = 0.0;
    while (i < upper) {
        pivot = data[q(lo+upper,2)];
        while (i <= j) {
            while (data[i] < pivot) {
                i = i+1;
            }
            while (data[j] > pivot) {
                j = j-1;
            }
            if (i <= j) {
                swap = data[i];
                data[i] = data[j];
                data[j] = swap;
                i = i+1;
                j = j-1;
            }
        }
        if (lo < j) {
            sortpart(data,lo,j);
        }
        lo = i;
        j = upper;
    }
}
function main() {
    let seed = Math.trunc(read());
    let t = 0;
    let i = 0;
    let checksum = 0.0;
    let data = new Float64Array(5000);
    let bad = 0;
    while (t < 100) {
        i = 0;
        while (i < 5000) {
            seed = (1664525*seed+1013904223)%4294967296;
            data[i] = Number(seed)/4294967296.0;
            i = i+1;
        }
        sortpart(data,0,4999);
        i = 0;
        while (i < 5000) {
            if (i > 0 && data[i] < data[i-1]) {
                bad = bad+1;
            }
            checksum = checksum+Number(i+1)*data[i];
            i = i+1;
        }
        t = t+1;
    }
    println(bad);
    println(checksum);
}
main();
