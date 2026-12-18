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
    let a = new Float64Array(250*250)
    let b = new Float64Array(250*250)
    let i = 0
    let j = 0
    while (read() < 255) {
        i = 0
        while (i < 250) {
            j = 0
            while (j < 250) {
                a[i*250+j] = (i*(j+2)+2)/250.0
                b[i*250+j] = (i*(j+3)+3)/250.0
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) process.exit(62)
        let t = 0
        while (t < 100) {
            i = 1
            while (i < 249) {
                j = 1
                while (j < 249) {
                    b[i*250+j] = 0.2*(a[i*250+j]+a[i*250+j-1]+a[i*250+j+1]+a[(i+1)*250+j]+a[(i-1)*250+j])
                    j = j+1
                }
                i = i+1
            }
            i = 1
            while (i < 249) {
                j = 1
                while (j < 249) {
                    a[i*250+j] = 0.2*(b[i*250+j]+b[i*250+j-1]+b[i*250+j+1]+b[(i+1)*250+j]+b[(i-1)*250+j])
                    j = j+1
                }
                i = i+1
            }
            t = t+1
        }
        send(2)
        if (read() !== 3) process.exit(63)
        digest(a)
    }
}
main()
