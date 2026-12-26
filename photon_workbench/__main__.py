from spcm_tagger.main import main
import sys

if __name__ == "__main__":
    sys.argv.insert(1, "--workbench")
    raise SystemExit(main())
