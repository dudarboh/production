BZ_TESLA = 2.0
MC_COLLECTION = "MCParticles"
TRACK_COLLECTION = "SiTracks_Refitted"
LINK_COLLECTIONS = ["CalohitMCTruthLink", "SiTracksMCTruthLink"]
HIT_COLLECTIONS = {
    "ECALBarrel": ("ECAL", "TOTAL"),
    "ECALEndcap": ("ECAL", "TOTAL"),
    "HCALBarrel": ("HCAL", "TOTAL"),
    "HCALEndcap": ("HCAL", "TOTAL"),
    "HCALOther": ("HCAL", "TOTAL"),
    "MUON": ("MUON", "TOTAL"),
}
PFO_COLLECTION = "PandoraPFOs"
