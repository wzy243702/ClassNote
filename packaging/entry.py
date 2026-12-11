"""Frozen GUI entry. A documented diagnostics argument supports offline release verification."""
import sys

if '--verify-runtime' in sys.argv:
    from release_verify import main
    main(sys.argv[sys.argv.index('--verify-runtime')+1:])
else:
    from gui import main
    main()
