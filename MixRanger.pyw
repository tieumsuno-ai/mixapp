import sys
if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--test":      # essai sans fenêtre, utilisé à la fabrication
        from mixranger import audio, scan
        for p in scan.find(sys.argv[2]):
            t = scan.read(p, sys.argv[2]); r = audio.analyze(p)
            print(p, t["new_artist"], "|", t["new_title"], "|", r["bpm"], r["camelot"], r["cutoff"])
        sys.exit(0)
    from mixranger.gui import main
    sys.exit(main())
