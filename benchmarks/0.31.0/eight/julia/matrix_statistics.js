// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
'use strict';
function q(a,b) {return Math.trunc(a/b)}
function println(a) {console.log(a)}
const input = require('fs').readFileSync(0); let off=0; function read(){return input[off++]}
// Block matrices P=[A B C D] and Q=[A B; C D], each block 5 by 5.
// The input is filled with independent draws from the polar normal sampler.
function normal(data, seed) {
    let i = 0;
    let x = 0.0;
    let y = 0.0;
    let r = 0.0;
    let s = seed;
    while (i < 100) {
        s = (1664525*s+1013904223)%4294967296;
        x = Number(s)/2147483648.0-1.0;
        s = (1664525*s+1013904223)%4294967296;
        y = Number(s)/2147483648.0-1.0;
        r = x*x + y*y;
        if (r < 1.0 && r > 0.0) {
            data[i] = x*Math.sqrt((0.0-2.0*Math.log(r))/r);
            i = i+1;
        }
    }
    return s;
}
function product(a, b, c, n, kmax) {
    let i = 0;
    let j = 0;
    let k = 0;
    while (i < n) {
        j = 0;
        while (j < n) {
            c[i*n+j] = 0.0;
            k = 0;
            while (k < kmax) {
                c[i*n+j] = c[i*n+j] + a[i*kmax+k]*b[k*n+j];
                k = k+1;
            }
            j = j+1;
        }
        i = i+1;
    }
}
function moment(x, tr, first, second, m, n) {
    let i = 0;
    let j = 0;
    let result = 0.0;
    while (i < m) {
        j = 0;
        while (j < n) {
            tr[j*m+i] = x[i*n+j];
            j = j+1;
        }
        i = i+1;
    }
    product(tr,x,first,n,m);
    product(first,first,second,n,n);
    product(second,second,first,n,n);
    i = 0;
    while (i < n) {
        result = result+first[i*n+i];
        i = i+1;
    }
    return result;
}
function ratio(a) {
    let sum = 0.0;
    let square = 0.0;
    let i = 0;
    while (i < 1000) {
        sum = sum+a[i];
        square = square+a[i]*a[i];
        i = i+1;
    }
    return Math.sqrt(1000.0*(1000.0*square-sum*sum)/(999.0*sum*sum));
}
function main() {
    let seed = Math.trunc(read());
    let data = new Float64Array(100);
    let wide = new Float64Array(100);
    let square = new Float64Array(100);
    let tr = new Float64Array(100);
    let first = new Float64Array(400);
    let second = new Float64Array(400);
    let u = new Float64Array(1000);
    let v = new Float64Array(1000);
    let t = 0;
    let i = 0;
    let block = 0;
    let r = 0;
    let c = 0;
    while (t < 1000) {
        seed = normal(data,seed);
        i = 0;
        while (i < 100) {
            block = q(i,25);
            r = q(i,5)%5;
            c = i%5;
            wide[20*r+5*block+c] = data[i];
            square[10*(5*q(block,2)+r)+5*(block%2)+c] = data[i];
            i = i+1;
        }
        u[t] = moment(wide,tr,first,second,5,20);
        v[t] = moment(square,tr,first,second,10,10);
        t = t+1;
    }
    println(ratio(u));
    println(ratio(v));
}
main();
