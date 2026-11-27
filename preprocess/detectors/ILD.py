BZ_TESLA = 2.0
MC_COLLECTION = "MCParticles"
TRACK_COLLECTIONS = {"tracks": "MarlinTrkTracks"}
# Later collections overwrite earlier ones, so direct MC links take precedence over the sim-hit fallback
LINK_COLLECTIONS = [
    "EcalBarrelRelationsSimRec",
    "EcalEndcapsRelationsSimRec",
    "EcalEndcapRingRelationsSimRec",
    "HcalBarrelRelationsSimRec",
    "HcalEndcapsRelationsSimRec",
    "HcalEndcapRingRelationsSimRec",
    "RelationMuonHit",
    "CalohitMCTruthLink",
    "MarlinTrkTracksMCTruthLink",
]
HIT_COLLECTIONS = {
    "EcalBarrelCollectionRec": ("ECAL", "TOTAL"),
    "EcalEndcapsCollectionRec": ("ECAL", "TOTAL"),
    "EcalEndcapRingCollectionRec": ("ECAL", "TOTAL"),
    "HcalBarrelCollectionRec": ("HCAL", "TOTAL"),
    "HcalEndcapsCollectionRec": ("HCAL", "TOTAL"),
    "HcalEndcapRingCollectionRec": ("HCAL", "TOTAL"),
    "MUON": ("MUON", "TOTAL"),
}
PARTICLE_COLLECTIONS = {"pandora": "PandoraPFOs"}
