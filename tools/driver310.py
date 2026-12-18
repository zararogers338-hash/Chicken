"""Start the extended backend as an import, so CPython checks the
shipped hash-based cache for the main module as well as its dependencies."""
import sys
import os
sys.path.insert(0,os.path.dirname(os.path.realpath(__file__)))
import kun_native
if __name__=='__main__':
    try:sys.exit(kun_native.main())
    except (OSError,ValueError,RuntimeError,kun_native.subprocess.CalledProcessError) as error:
        print('Kun native:',error,file=sys.stderr)
        sys.exit(65)
