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
    let a = new Float64Array(116*124)
    let x = new Float64Array(124)
    let y = new Float64Array(124)
    let tmp = new Float64Array(116)
    let i = 0
    let j = 0
    while (read() < 255) {
        i = 0
        while (i < 124) {
            x[i] = 1.0 + (i)/124.0
            i = i+1
        }
        i = 0
        while (i < 116) {
            j = 0
            while (j < 124) {
                a[i*124+j] = ((i+j)%124)/580.0
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) process.exit(62)
        j = 0
        while (j < 124) {
            y[j] = 0.0
            j = j+1
        }
        i = 0
        while (i < 116) {
            tmp[i] = 0.0
            j = 0
            while (j < 124) {
                tmp[i] = tmp[i] + a[i*124+j]*x[j]
                j = j+1
            }
            j = 0
            while (j < 124) {
                y[j] = y[j] + a[i*124+j]*tmp[i]
                j = j+1
            }
            i = i+1
        }
        send(2)
        if (read() !== 3) process.exit(63)
        digest(y)
    }
}
main()
