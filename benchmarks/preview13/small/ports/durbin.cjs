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
    let r = new Float64Array(120)
    let y = new Float64Array(120)
    let z = new Float64Array(120)
    let i = 0
    let k = 0
    let alpha = 0.0
    let beta = 0.0
    let sum = 0.0
    while (read() < 255) {
        i = 0
        while (i < 120) {
            r[i] = (121-i)
            i = i+1
        }
        send(1)
        if (read() !== 2) process.exit(62)
        y[0] = 0.0-r[0]
        beta = 1.0
        alpha = 0.0-r[0]
        k = 1
        while (k < 120) {
            beta = (1.0-alpha*alpha)*beta
            sum = 0.0
            i = 0
            while (i < k) {
                sum = sum + r[k-i-1]*y[i]
                i = i+1
            }
            alpha = (0.0-(r[k]+sum))/beta
            i = 0
            while (i < k) {
                z[i] = y[i] + alpha*y[k-i-1]
                i = i+1
            }
            i = 0
            while (i < k) {
                y[i] = z[i]
                i = i+1
            }
            y[k] = alpha
            k = k+1
        }
        send(2)
        if (read() !== 3) process.exit(63)
        digest(y)
    }
}
main()
