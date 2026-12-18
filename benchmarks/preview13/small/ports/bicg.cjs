// PolyBench/C 4.2.1 beta JavaScript port, SMALL. See the included PolyBench/C license.
'use strict';
const fs = require('node:fs')
const token = Buffer.alloc(1)
const read = () => fs.readSync(0,token,0,1,null) === 1 ? token[0] : 255
const send = v => fs.writeSync(1,String(v)+'\n')
function digest(values) {
    const bits = new BigUint64Array(values.buffer)
    let h = 1469598103934665603n
    let g = 7809847782465536322n
    for (let j=0; j<bits.length; ++j) {
        h = BigInt.asUintN(64,h*1099511628211n + bits[j])
        g = BigInt.asUintN(64,g*11400714819323198485n + bits[j])
    }
    send(h)
    send(g)
}
function main() {
    let a = new Float64Array(124*116)
    let r = new Float64Array(124)
    let p = new Float64Array(116)
    let s = new Float64Array(116)
    let q = new Float64Array(124)
    let i = 0
    let j = 0
    while (read() < 255) {
        i = 0
        while (i < 116) {
            p[i] = (i%116)/116.0
            i = i+1
        }
        i = 0
        while (i < 124) {
            r[i] = (i%124)/124.0
            j = 0
            while (j < 116) {
                a[i*116+j] = (i*(j+1)%124)/124.0
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) process.exit(62)
        j = 0
        while (j < 116) {
            s[j] = 0.0
            j = j+1
        }
        i = 0
        while (i < 124) {
            q[i] = 0.0
            j = 0
            while (j < 116) {
                s[j] = s[j] + r[i]*a[i*116+j]
                q[i] = q[i] + a[i*116+j]*p[j]
                j = j+1
            }
            i = i+1
        }
        send(2)
        if (read() !== 3) process.exit(63)
        digest(s)
        digest(q)
    }
}
main()
