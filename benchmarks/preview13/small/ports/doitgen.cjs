// PolyBench/C 4.2.1 beta JavaScript port, SMALL. See ../LICENSE.txt.
'use strict';
const fs = require('node:fs')
const token = Buffer.alloc(1)
const read = () => fs.readSync(0,token,0,1,null) === 1 ? token[0] : 255
const send = v => fs.writeSync(1,String(v)+'\n')
function digest(values) {
    const bits = new BigUint64Array(values.buffer)
    let h = 1469598103934665603n
    let g = 7809847782465536322n
    let j = 0
    j = 0
    while (j < values.length) {
        let v = bits[j]
        h = BigInt.asUintN(64,h*1099511628211n + v)
        g = BigInt.asUintN(64,g*11400714819323198485n + v)
        j = j+1
    }
    send(h)
    send(g)
}

function main() {
    let a = new Float64Array(25*20*30)
    let c = new Float64Array(30*30)
    let acc = new Float64Array(30)
    let r = 0
    let q = 0
    let p = 0
    let s = 0
    while (read() < 255) {
        r = 0
        while (r < 25) {
            q = 0
            while (q < 20) {
                p = 0
                while (p < 30) {
                    a[r*600+q*30+p] = Number((r*q+p)%30)/30.0
                    p = p+1
                }
                q = q+1
            }
            r = r+1
        }
        r = 0
        while (r < 30) {
            q = 0
            while (q < 30) {
                c[r*30+q] = Number(r*q%30)/30.0
                q = q+1
            }
            r = r+1
        }
        send(1)
        if (read() !== 2) { process.exit(62) }
        r = 0
        while (r < 25) {
            q = 0
            while (q < 20) {
                p = 0
                while (p < 30) {
                    acc[p] = 0.0
                    s = 0
                    while (s < 30) {
                        acc[p] = acc[p] + a[r*600+q*30+s] * c[s*30+p]
                        s = s+1
                    }
                    p = p+1
                }
                p = 0
                while (p < 30) {
                    a[r*600+q*30+p] = acc[p]
                    p = p+1
                }
                q = q+1
            }
            r = r+1
        }
        send(2)
        if (read() !== 3) { process.exit(63) }
        digest(a)
    }
}
main()
