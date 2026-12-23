from mixranger.names import propose, filename, split_number, safe, full_title
C = [
 # tag artiste, tag titre, nom de fichier, piste -> attendu
 ("", "", "03_Bruno_Mars_-_24K_Magic_(Stef_Konstan_Edit)", None, "Bruno Mars", "24K Magic (Stef Konstan Edit)"),
 ("Mark Ronson", "Uptown Funk", "02_Mark Ronson Feat Bruno Mars - Uptown Funk (Extended Mix)", 2, "Mark Ronson", "Uptown Funk (Extended Mix)"),
 ("", "", "50 Cent - In Da Club", None, "50 Cent", "In Da Club"),
 ("", "", "2 Unlimited - No Limit", None, "2 Unlimited", "No Limit"),
 ("", "", "112 - Cupid", None, "112", "Cupid"),
 ("", "", "01 - 50 Cent - In Da Club", None, "50 Cent", "In Da Club"),
 ("Nena", "99 Luftballons", "99 Luftballons", 3, "Nena", "99 Luftballons"),
 ("Kassav'", "Zouk La Se Sel Medikaman", "01 Zouk La Se Sel Medikaman", 1, "Kassav'", "Zouk La Se Sel Medikaman"),
 ("", "", "Daft Punk - One More Time (Official Video) [HD]", None, "Daft Punk", "One More Time"),
 ("www.site-mp3.com", "BORN TO BE ALIVE", "Patrick Hernandez - Born To Be Alive", None, "Patrick Hernandez", "Born To Be Alive"),
 ("Artiste inconnu", "Piste 4", "ABBA - Dancing Queen (1)", 4, "ABBA", "Dancing Queen"),
 ("ABBA", "Dancing Queen", "x", None, "ABBA", "Dancing Queen"),
 ("ROSÉ & Bruno Mars", "APT.", "06_ROSE & Bruno Mars - APT.", 6, "ROSÉ & Bruno Mars", "APT."),
 ("", "", "01_Can_t Take My Eyes Off You (Extended Mix By Fuvi Clan)", None, "", "Can't Take My Eyes Off You (Extended Mix By Fuvi Clan)"),
 ("", "Gala - Freed From Desire", "07 Gala", 7, "Gala", "Freed From Desire"),
 ("Jay-Z ft. Alicia Keys", "Empire State of Mind", "e", None, "Jay-Z feat. Alicia Keys", "Empire State of Mind"),
 ("", "", "Dr. Dre - Still D.R.E. ft. Snoop Dogg", None, "Dr. Dre", "Still D.R.E. feat. Snoop Dogg"),
 ("AC/DC", "T.N.T.", "x", None, "AC/DC", "T.N.T."),
 ("", "", "Кино - Группа крови", None, "Кино", "Группа крови"),
 ("will.i.am", "Scream & Shout", "x", None, "will.i.am", None),
]
bad = 0
for a, t, f, n, ea, et in C:
    r = propose(a, t, f, n)
    if ea is not None and r[0] != ea or et is not None and r[1] != et:
        bad += 1; print("ECART", (a, t, f), "->", r, "attendu", (ea, et))
assert safe("AC/DC: Live?") == "AC-DC - Live"
assert full_title("Danza (feat. X) (Original Mix)") == "danza", full_title("Danza (feat. X) (Original Mix)")
print("écarts:", bad); assert not bad
