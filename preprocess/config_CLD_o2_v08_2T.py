BZ_TESLA = 2.0
MC_COLLECTION = "MCParticles"
TRACK_COLLECTIONS = {"tracks": "SiTracks_Refitted"}
LINK_COLLECTIONS = ["CalohitMCTruthLink", "SiTracksMCTruthLink"]
HIT_COLLECTIONS = {
    "ECALBarrel": ("ECAL", "TOTAL"),
    "ECALEndcap": ("ECAL", "TOTAL"),
    "HCALBarrel": ("HCAL", "TOTAL"),
    "HCALEndcap": ("HCAL", "TOTAL"),
    "HCALOther": ("HCAL", "TOTAL"),
    "MUON": ("MUON", "TOTAL"),
}
PARTICLE_COLLECTIONS = {"pandora": "PandoraPFOs"}
TRACKER_HIT_COLLECTIONS = {
    "VXDTrackerHits": ("VERTEX", "VXDTrackerHitRelations"),
    "VXDEndcapTrackerHits": ("VERTEX", "VXDEndcapTrackerHitRelations"),
    "ITrackerHits": ("INNER", "InnerTrackerBarrelHitsRelations"),
    "ITrackerEndcapHits": ("INNER", "InnerTrackerEndcapHitsRelations"),
    "OTrackerHits": ("OUTER", "OuterTrackerBarrelHitsRelations"),
    "OTrackerEndcapHits": ("OUTER", "OuterTrackerEndcapHitsRelations"),
}
