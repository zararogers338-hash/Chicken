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
    let a = new Float64Array(40*70)
    let b = new Float64Array(70*50)
    let c = new Float64Array(50*80)
    let d = new Float64Array(40*80)
    let tmp = new Float64Array(40*50)
    let k = 0
    let i = 0
    let j = 0
    while (read() < 255) {
        i = 0
        while (i < 40) {
            j = 0
            while (j < 70) {
                a[i*70+j] = ((i*j+1)%40)/40.0
                j = j+1
            }
            i = i+1
        }
        i = 0
        while (i < 70) {
            j = 0
            while (j < 50) {
                b[i*50+j] = (i*(j+1)%50)/50.0
                j = j+1
            }
            i = i+1
        }
        i = 0
        while (i < 50) {
            j = 0
            while (j < 80) {
                c[i*80+j] = ((i*(j+3)+1)%80)/80.0
                j = j+1
            }
            i = i+1
        }
        i = 0
        while (i < 40) {
            j = 0
            while (j < 80) {
                d[i*80+j] = (i*(j+2)%70)/70.0
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) process.exit(62)
        i = 0
        while (i < 40) {
            j = 0
            while (j < 50) {
                tmp[i*50+j] = 0.0
                k = 0
                while (k < 70) {
                    tmp[i*50+j] = tmp[i*50+j] + 1.5*a[i*70+k]*b[k*50+j]
                    k = k+1
                }
                j = j+1
            }
            i = i+1
        }
        i = 0
        while (i < 40) {
            j = 0
            while (j < 80) {
                d[i*80+j] = d[i*80+j]*1.2
                k = 0
                while (k < 50) {
                    d[i*80+j] = d[i*80+j] + tmp[i*50+k]*c[k*80+j]
                    k = k+1
                }
                j = j+1
            }
            i = i+1
        }
        send(2)
        if (read() !== 3) process.exit(63)
        digest(d)
    }
}
main()
