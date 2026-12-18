// PolyBench/C 4.2.1 beta JavaScript port, MEDIUM. See LICENSE.txt.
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
    let a = new Float64Array(390*410)
    let x = new Float64Array(410)
    let y = new Float64Array(410)
    let tmp = new Float64Array(390)
    let i = 0
    let j = 0
    while (read() < 255) {
        i = 0
        while (i < 410) {
            x[i] = 1.0 + (i)/410.0
            i = i+1
        }
        i = 0
        while (i < 390) {
            j = 0
            while (j < 410) {
                a[i*410+j] = ((i+j)%410)/1950.0
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) process.exit(62)
        let r = 0
        while (r < 4) {
            j = 0
            while (j < 410) {
                y[j] = 0.0
                j = j+1
            }
            i = 0
            while (i < 390) {
                tmp[i] = 0.0
                j = 0
                while (j < 410) {
                    tmp[i] = tmp[i] + a[i*410+j]*x[j]
                    j = j+1
                }
                j = 0
                while (j < 410) {
                    y[j] = y[j] + a[i*410+j]*tmp[i]
                    j = j+1
                }
                i = i+1
            }
            r = r+1
        }
        send(2)
        if (read() !== 3) process.exit(63)
        digest(y)
    }
}
main()
