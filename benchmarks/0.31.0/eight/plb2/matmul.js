// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
'use strict';
function q(a,b) {return Math.trunc(a/b)}
function println(a) {console.log(a)}
const input = require('fs').readFileSync(0); let off=0; function read(){return input[off++]}
// Dense matrices streamed in complete 250 by 250 panels.
// Each output is computed, consumed in a checksum and released.
function fill(a, r, c, n, tile) {
    let tmp = 1.0 / Number(n) / Number(n);
    let i = 0;
    let j = 0;
    while (i < tile) {
        j = 0;
        while (j < tile) {
            a[i*tile+j] = tmp * Number((r+i)-(c+j)) * Number((r+i)+(c+j));
            j = j+1;
        }
        i = i+1;
    }
}
function multiply(n, a, b, c) {
    let i = 0;
    let k = 0;
    let j = 0;
    while (i < n) {
        k = 0;
        while (k < n) {
            j = 0;
            while (j < n) {
                c[i*n+j] = c[i*n+j] + a[i*n+k]*b[k*n+j];
                j = j+1;
            }
            k = k+1;
        }
        i = i+1;
    }
}

function main() {
    let top = Math.trunc(read());
    let n = top*256 + Math.trunc(read());
    let tile = 250;
    let a = new Float64Array(tile*tile);
    let b = new Float64Array(tile*tile);
    let c = new Float64Array(tile*tile);
    let i = 0;
    let j = 0;
    let k = 0;
    let p = 0;
    let mid = q(n,2);
    let value = 0.0;
    let total = 0.0;
    while (i < n) {
        j = 0;
        while (j < n) {
            p = 0;
            while (p < tile*tile) {
                c[p] = 0.0;
                p = p+1;
            }
            k = 0;
            while (k < n) {
                fill(a,i,k,n,tile);
                fill(b,k,j,n,tile);
                multiply(tile,a,b,c);
                k = k+tile;
            }
            if (i <= mid && mid < i+tile && j <= mid && mid < j+tile) {
                value = c[(mid-i)*tile+mid-j];
            }
            p = 0;
            while (p < tile*tile) {
                total = total + c[p];
                p = p+1;
            }
            j = j+tile;
        }
        i = i+tile;
    }
    println(value);
    println(total);
}
main();
