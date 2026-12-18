// The controller sends a one-byte repetition count and a big-endian size.
fn main() {
    let reps = int(read())
    while reps > 0 {
        let hi = int(read())
        let size = hi * 256 + int(read())
        let i = 0
        let sum = 0
        while i < reps {
            sum = sum + bench(size)
            i = i + 1
        }
        println(sum)
        reps = int(read())
    }
}
