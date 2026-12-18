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
    for (let j=0; j<bits.length; ++j) {
        h = BigInt.asUintN(64,h*1099511628211n + bits[j])
        g = BigInt.asUintN(64,g*11400714819323198485n + bits[j])
    }
    send(h)
    send(g)
}
function main() {
    let a = new Float64Array(60*80)
    let q = new Float64Array(60*80)
    let r = new Float64Array(80*80)
    let i = 0
    let j = 0
    let k = 0
    let nrm = 0.0
    while (read() < 255) {
        i = 0
        while (i < 60) {
            j = 0
            while (j < 80) {
                a[i*80+j] = ((i*j)%60)/60.0*100.0 + 10.0
                q[i*80+j] = 0.0
                j = j+1
            }
            i = i+1
        }
        i = 0
        while (i < 80) {
            j = 0
            while (j < 80) {
                r[i*80+j] = 0.0
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) process.exit(62)
        k = 0
        while (k < 80) {
            nrm = 0.0
            i = 0
            while (i < 60) {
                nrm = nrm + a[i*80+k]*a[i*80+k]
                i = i+1
            }
            r[k*80+k] = Math.sqrt(nrm)
            i = 0
            while (i < 60) {
                q[i*80+k] = a[i*80+k] / r[k*80+k]
                i = i+1
            }
            j = k+1
            while (j < 80) {
                r[k*80+j] = 0.0
                i = 0
                while (i < 60) {
                    r[k*80+j] = r[k*80+j] + q[i*80+k]*a[i*80+j]
                    i = i+1
                }
                i = 0
                while (i < 60) {
                    a[i*80+j] = a[i*80+j] - q[i*80+k]*r[k*80+j]
                    i = i+1
                }
                j = j+1
            }
            k = k+1
        }
        send(2)
        if (read() !== 3) process.exit(63)
        digest(r)
        digest(q)
    }
}
main()
