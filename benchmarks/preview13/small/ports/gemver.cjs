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
    let u1 = new Float64Array(120)
    let u2 = new Float64Array(120)
    let v1 = new Float64Array(120)
    let v2 = new Float64Array(120)
    let y = new Float64Array(120)
    let z = new Float64Array(120)
    let x = new Float64Array(120)
    let w = new Float64Array(120)
    let i = 0
    let j = 0
    while (read() < 255) {
        i = 0
        while (i < 120) {
            u1[i] = (i)
            u2[i] = ((i+1)/120.0)/2.0
            v1[i] = ((i+1)/120.0)/4.0
            v2[i] = ((i+1)/120.0)/6.0
            y[i] = ((i+1)/120.0)/8.0
            z[i] = ((i+1)/120.0)/9.0
            x[i] = 0.0
            w[i] = 0.0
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
                a[i*120+j] = a[i*120+j] + u1[i]*v1[j] + u2[i]*v2[j]
                j = j+1
            }
            i = i+1
        }
        i = 0
        while (i < 120) {
            j = 0
            while (j < 120) {
                x[i] = x[i] + 1.2*a[j*120+i]*y[j]
                j = j+1
            }
            i = i+1
        }
        i = 0
        while (i < 120) {
            x[i] = x[i] + z[i]
            i = i+1
        }
        i = 0
        while (i < 120) {
            j = 0
            while (j < 120) {
                w[i] = w[i] + 1.5*a[i*120+j]*x[j]
                j = j+1
            }
            i = i+1
        }
        send(2)
        if (read() !== 3) process.exit(63)
        digest(w)
    }
}
main()
