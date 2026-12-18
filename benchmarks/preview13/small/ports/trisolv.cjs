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
    let l = new Float64Array(120*120)
    let b = new Float64Array(120)
    let x = new Float64Array(120)
    let i = 0
    let j = 0
    while (read() < 255) {
        i = 0
        while (i < 120) {
            x[i] = 0.0 - 999.0
            b[i] = (i)
            j = 0
            while (j <= i) {
                l[i*120+j] = (i+120-j+1)*2.0/120.0
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) process.exit(62)
        i = 0
        while (i < 120) {
            x[i] = b[i]
            j = 0
            while (j < i) {
                x[i] = x[i] - l[i*120+j]*x[j]
                j = j+1
            }
            x[i] = x[i] / l[i*120+i]
            i = i+1
        }
        send(2)
        if (read() !== 3) process.exit(63)
        digest(x)
    }
}
main()
