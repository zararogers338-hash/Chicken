// Independent benchmark entrypoint. Same loop order and checks as sibling Kun source.
'use strict';
function q(a,b) {return Math.trunc(a/b)}
function println(a) {console.log(a)}
// Atkin toggles stored in 32-bit words. Every decimal prefix has a two-bit
// trie slot: 0 absent, 1 branch, 2 terminal. Child d of p lives at 10*p+d.
function toggle(words, powers, k) {
    let p = q(k,32);
    let m = powers[k%32];
    if (q(words[p],m)%2==0) {
        words[p] = words[p]+m;
    } else {
        words[p] = words[p]-m;
    }
}
function marked(words, powers, k) {
    return q(words[q(k,32)],powers[k%32])%2;
}
function sieve(n, words, powers) {
    if (n >= 2) {
        toggle(words,powers,2);
    }
    if (n >= 3) {
        toggle(words,powers,3);
    }
    let x = 1;
    let y = 0;
    let k = 0;
    while (x*x < n) {
        y = 1;
        while (y*y < n) {
            k = 4*x*x+y*y;
            if (k <= n && (k%12==1 || k%12==5)) {
                toggle(words,powers,k);
            }
            k = 3*x*x+y*y;
            if (k <= n && k%12==7) {
                toggle(words,powers,k);
            }
            k = 3*x*x-y*y;
            if (x > y && k <= n && k%12==11) {
                toggle(words,powers,k);
            }
            y = y+1;
        }
        x = x+1;
    }
    x = 5;
    while (x*x <= n) {
        if (marked(words,powers,x)!=0) {
            k = x*x;
            while (k <= n) {
                if (marked(words,powers,k)!=0) {
                    toggle(words,powers,k);
                }
                k = k+x*x;
            }
        }
        x = x+1;
    }
}
function node(trie, powers, key) {
    return q(trie[q(key,16)],powers[(key%16)*2])%4;
}
function insertkey(trie, powers, key) {
    let p = key;
    let status = 2;
    let ix = 0;
    while (p > 0) {
        if (node(trie,powers,p)!=0) {
            return;
        }
        ix = q(p,16);
        trie[ix] = trie[ix]+status*powers[2*(p%16)];
        p = q(p,10);
        status = 1;
    }
}
function solve(n, prefix) {
    let mask = new Uint32Array(32);
    mask[0] = 1;
    let i = 1;
    while (i < 32) {
        mask[i] = mask[i-1]*2;
        i = i+1;
    }
    let flags = new Uint32Array(q(n,32)+1);
    let trie = new Uint32Array(q(n,16)+1);
    sieve(n,flags,mask);
    let count = 0;
    i = 2;
    while (i <= n) {
        if (marked(flags,mask,i)!=0) {
            insertkey(trie,mask,i);
            count = count+1;
        }
        i = i+1;
    }
    println(count);
    let div = 1;
    while (div*10 <= prefix) {
        div = div*10;
    }
    let p = 0;
    while (div > 0) {
        p = p*10+q(prefix,div)%10;
        if (p > n || node(trie,mask,p)==0) {
            return;
        }
        div = q(div,10);
    }
    // Both benchmark subtrees have fewer than 256 nodes. Ascending digits
    // within each level give increasing numeric order without a second sort.
    let pending = new Uint32Array(256);
    let first = 0;
    let last = 1;
    let d = 0;
    let child = 0;
    pending[0] = p;
    while (first < last) {
        p = pending[first];
        first = first+1;
        if (node(trie,mask,p)==2) {
            println(p);
        }
        d = 0;
        while (d < 10) {
            child = p*10+d;
            if (child <= n && node(trie,mask,child)!=0) {
                if (last >= 256) {
                    println(-1);
                    return;
                }
                pending[last] = child;
                last = last+1;
            }
            d = d+1;
        }
    }
}
function main() {
    solve(100,2);
    solve(5000000,32338);
}
main();
