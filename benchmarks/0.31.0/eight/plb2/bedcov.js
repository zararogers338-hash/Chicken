// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
'use strict';
function q(a,b) {return Math.trunc(a/b)}
function println(a) {console.log(a)}
const input = require('fs').readFileSync(0); let off=0; function read(){return input[off++]}
// PLB2 bedcov. Range partitioning bounds the memory used by the implicit tree.
// Every intersecting interval is considered in each touched coordinate range.
function highxor(x, step, tab) {
    let y = q(x,step);
    let a = tab[x%256+256*(y%256)];
    let b = tab[q(x,256)%256+256*(q(y,256)%256)];
    let c = tab[q(x,65536)%256+256*q(y,65536)];
    return q(x,16777216)*16777216 + c*65536 + b*256 + a;
}
function mix(x, tab) {
    let z = (Math.imul(highxor(x,65536,tab),569420461)>>>0);
    z = (Math.imul(highxor(z,32768,tab),1935289751)>>>0);
    return highxor(z,32768,tab);
}
// A record packs start and length as start*16384+length.
function sortbypos(data, lo, hi) {
    let i = lo;
    let j = hi;
    let pivot = data[q(lo+hi,2)];
    let swap = 0;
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
        sortbypos(data,lo,j);
    }
    if (i < hi) {
        sortbypos(data,i,hi);
    }
}
function buildtree(data, mx, lo, hi) {
    if (lo >= hi) {
        return 0;
    }
    let mid = q(lo+hi,2);
    let e = q(data[mid],16384)+data[mid]%16384;
    let l = buildtree(data,mx,lo,mid);
    let r = buildtree(data,mx,mid+1,hi);
    if (e < l) {
        e = l;
    }
    if (e < r) {
        e = r;
    }
    mx[mid] = e;
    return e;
}
// A sorted walk merges the returned hits without allocating a result vector.
function visit(data, mx, lo, hi, a, b, state) {
    let mid = q(lo+hi,2);
    if (lo >= hi || mx[mid] <= a) {
        return;
    }
    let start = q(data[mid],16384);
    let stop = start+data[mid]%16384;
    if (lo < mid) {
        visit(data,mx,lo,mid,a,b,state);
    }
    if (start < b) {
        if (start < state[0]) {
            start = state[0];
        }
        if (stop > b) {
            stop = b;
        }
        if (start < stop) {
            state[0] = stop;
            state[1] = state[1]+stop-start;
        }
        if (mid+1 < hi) {
            visit(data,mx,mid+1,hi,a,b,state);
        }
    }
}
function main() {
    let n = 0;
    let i = 0;
    while (i < 4) {
        n = n*256+Math.trunc(read());
        i = i+1;
    }
    let tab = new Int32Array(65536);
    let data = new Float64Array(200000);
    let mx = new Int32Array(200000);
    let state = new Float64Array(2);
    let x = 0;
    let y = 0;
    let b = 0;
    let lo = 0;
    let hi = 0;
    let part = 0;
    let parts = 1;
    let side = 0;
    let s = 0;
    let e = 0;
    let size = 0;
    let largest = 0;
    if (n > 195000) {
        parts = 6;
    }
    i = 0;
    while (i < 65536) {
        x = i%256;
        y = q(i,256);
        b = 1;
        while (b < 256) {
            if (q(x,b)%2 != q(y,b)%2) {
                tab[i] = tab[i]+b;
            }
            b = b*2;
        }
        i = i+1;
    }
    while (part < parts) {
        lo = q(268451840*part,parts);
        hi = q(268451840*(part+1),parts);
        x = 11;
        size = 0;
        side = 0;
        while (side < 2) {
            i = 0;
            while (i < n) {
                x = (x+2654435769)%4294967296;
                s = mix(x,tab)%268435456;
                x = (x+2654435769)%4294967296;
                if (s < hi && s+16384 > lo) {
                    e = s+mix(x,tab)%16384;
                    if (s < lo) {
                        s = lo;
                    }
                    if (e > hi) {
                        e = hi;
                    }
                    if (s < e) {
                        if (side==0) {
                            data[size] = s*16384+e-s;
                            size = size+1;
                        } else {
                            state[0] = s;
                            visit(data,mx,0,size,s,e,state);
                        }
                    }
                }
                i = i+1;
            }
            if (side==0 && size > 0) {
                sortbypos(data,0,size-1);
                largest = buildtree(data,mx,0,size);
            }
            side = side+1;
        }
        part = part+1;
    }
    println(state[1]);
}
main();
