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
    let a = new Float64Array(60*60)
    let b = new Float64Array(60*80)
    let c = new Float64Array(60*80)
    let k = 0
    let temp = 0.0
    let i = 0
    let j = 0
    while (read() < 255) {
        i = 0
        while (i < 60) {
            j = 0
            while (j < 80) {
                c[i*80+j] = ((i+j)%100)/60.0
                b[i*80+j] = ((80+i-j)%100)/60.0
                j = j+1
            }
            i = i+1
        }
        i = 0
        while (i < 60) {
            j = 0
            while (j < i+1) {
                a[i*60+j] = ((i+j)%100)/60.0
                j = j+1
            }
            j = i+1
            while (j < 60) {
                a[i*60+j] = -999.0
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) process.exit(62)
        i = 0
        while (i < 60) {
            j = 0
            while (j < 80) {
                temp = 0.0
                k = 0
                while (k < i) {
                    c[k*80+j] = c[k*80+j] + 1.5*b[i*80+j]*a[i*60+k]
                    temp = temp + b[k*80+j]*a[i*60+k]
                    k = k+1
                }
                c[i*80+j] = 1.2*c[i*80+j] + 1.5*b[i*80+j]*a[i*60+i] + 1.5*temp
                j = j+1
            }
            i = i+1
        }
        send(2)
        if (read() !== 3) process.exit(63)
        digest(c)
    }
}
main()
