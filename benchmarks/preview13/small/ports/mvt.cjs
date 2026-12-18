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
    let a = new Float64Array(120*120)
    let x1 = new Float64Array(120)
    let x2 = new Float64Array(120)
    let y1 = new Float64Array(120)
    let y2 = new Float64Array(120)
    let i = 0
    let j = 0
    while (read() < 255) {
        i = 0
        while (i < 120) {
            x1[i] = (i%120)/120.0
            x2[i] = ((i+1)%120)/120.0
            y1[i] = ((i+3)%120)/120.0
            y2[i] = ((i+4)%120)/120.0
            j = 0
            while (j < 120) {
                a[i*120+j] = (i*j%120)/120.0
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) process.exit(62)
        i = 0
        while (i < 120) {
            j = 0
            while (j < 120) {
                x1[i] = x1[i] + a[i*120+j]*y1[j]
                j = j+1
            }
            i = i+1
        }
        i = 0
        while (i < 120) {
            j = 0
            while (j < 120) {
                x2[i] = x2[i] + a[j*120+i]*y2[j]
                j = j+1
            }
            i = i+1
        }
        send(2)
        if (read() !== 3) process.exit(63)
        digest(x1)
        digest(x2)
    }
}
main()
