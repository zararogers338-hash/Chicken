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
    let a = new Float64Array(200*240)
    let b = new Float64Array(240*220)
    let c = new Float64Array(200*220)
    let k = 0
    let i = 0
    let j = 0
    while (read() < 255) {
        i = 0
        while (i < 200) {
            j = 0
            while (j < 220) {
                c[i*220+j] = ((i*j+1)%200)/200.0
                j = j+1
            }
            i = i+1
        }
        i = 0
        while (i < 200) {
            j = 0
            while (j < 240) {
                a[i*240+j] = (i*(j+1)%240)/240.0
                j = j+1
            }
            i = i+1
        }
        i = 0
        while (i < 240) {
            j = 0
            while (j < 220) {
                b[i*220+j] = (i*(j+2)%220)/220.0
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) process.exit(62)
        i = 0
        while (i < 200) {
            j = 0
            while (j < 220) {
                c[i*220+j] = c[i*220+j]*1.2
                j = j+1
            }
            k = 0
            while (k < 240) {
                j = 0
                while (j < 220) {
                    c[i*220+j] = c[i*220+j] + 1.5*a[i*240+k]*b[k*220+j]
                    j = j+1
                }
                k = k+1
            }
            i = i+1
        }
        send(2)
        if (read() !== 3) process.exit(63)
        digest(c)
    }
}
main()
