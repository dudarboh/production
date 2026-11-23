BZ_TESLA = 2.0
MC_COLLECTION = "MCParticles"
TRACK_COLLECTIONS = {"tracks": "TracksFromGenParticles"}
LINK_COLLECTIONS = ["SCEPCal_CaloHitMCParticleLinks", "DRTube_CaloHitMCParticleLinks", "TracksFromGenParticlesAssociation", "MSTrackerHitRelations"]
HIT_COLLECTIONS = {
    "SCEPCal_digi_cheren": ("ECAL", "CHER"),
    "SCEPCal_digi_scint": ("ECAL", "SCINT"),
    "DRETScinRight_digi": ("HCAL", "SCINT"),
    "DRETScinLeft_digi": ("HCAL", "SCINT"),
    "DRETCherRight_digi": ("HCAL", "CHER"),
    "DRETCherLeft_digi": ("HCAL", "CHER"),
    "DRBTScin_digi": ("HCAL", "SCINT"),
    "DRBTCher_digi": ("HCAL", "CHER"),
    "MSTrackerHits": ("MUON", "TOTAL"),
}
