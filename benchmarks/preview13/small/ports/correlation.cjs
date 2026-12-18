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
    let data = new Float64Array(100*80)
    let mean = new Float64Array(80)
    let stddev = new Float64Array(80)
    let corr = new Float64Array(80*80)
    let i = 0
    let j = 0
    let k = 0
    let scale = 0.0
    while (read() < 255) {
        i = 0
        while (i < 100) {
            j = 0
            while (j < 80) {
                data[i*80+j] = (i*j)/80.0 + (i)
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) process.exit(62)
        j = 0
        while (j < 80) {
            mean[j] = 0.0
            i = 0
            while (i < 100) {
                mean[j] = mean[j] + data[i*80+j]
                i = i+1
            }
            mean[j] = mean[j] / 100.0
            j = j+1
        }
        j = 0
        while (j < 80) {
            stddev[j] = 0.0
            i = 0
            while (i < 100) {
                stddev[j] = stddev[j] + (data[i*80+j]-mean[j])*(data[i*80+j]-mean[j])
                i = i+1
            }
            stddev[j] = stddev[j]/100.0
            stddev[j] = Math.sqrt(stddev[j])
            if (stddev[j] <= 0.1) { stddev[j] = 1.0 }
            j = j+1
        }
        scale = Math.sqrt(100.0)
        i = 0
        while (i < 100) {
            j = 0
            while (j < 80) {
                data[i*80+j] = data[i*80+j]-mean[j]
                data[i*80+j] = data[i*80+j]/(scale*stddev[j])
                j = j+1
            }
            i = i+1
        }
        i = 0
        while (i < 79) {
            corr[i*80+i] = 1.0
            j = i+1
            while (j < 80) {
                corr[i*80+j] = 0.0
                k = 0
                while (k < 100) {
                    corr[i*80+j] = corr[i*80+j] + data[k*80+i]*data[k*80+j]
                    k = k+1
                }
                corr[j*80+i] = corr[i*80+j]
                j = j+1
            }
            i = i+1
        }
        corr[79*80+79] = 1.0
        send(2)
        if (read() !== 3) process.exit(63)
        digest(corr)
    }
}
main()
