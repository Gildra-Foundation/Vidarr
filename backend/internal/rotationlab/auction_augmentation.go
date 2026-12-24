package rotationlab

// SimC emits synthetic allies for an otherwise solo Augmentation player.
// The profileset metric is bound to actor zero, so a reordered report
// cannot be repaired by searching for the evoker after the simulation.
type simcActorIdentity struct {
	Name           string  `json:"name"`
	Specialization string  `json:"specialization"`
	Race           string  `json:"race"`
	Talents        *string `json:"talents"`
	Level          int     `json:"level"`
	Role           string  `json:"role"`
}

// The server uses Patchwerk even for its scripted events. DungeonRoute
// has a different ally roster and is not accepted by this contract.
var augmentationRaid = [...]struct{ name, role string }{
	{"Bob Shadow1", "spell"}, {"Bob Shadow2", "spell"}, {"Bob FDK", "spell"},
	{"Bob BM", "spell"}, {"Bob Flat1", "spell"}, {"Bob Demo", "spell"},
	{"Bob Healer1", "heal"}, {"Bob BDK", "tank"},
}

func validAuctionActors(spec string, count int, actor func(int) simcActorIdentity) bool {
	if spec == "restoration-druid" || spec == "restoration-shaman" {
		if count != 1 {
			return false
		}
		main := actor(0)
		expected := "Restoration Druid"
		if spec == "restoration-shaman" {
			expected = "Restoration Shaman"
		}
		return main.Role == "spell" && main.Specialization == expected && main.Level == 90 && main.Talents != nil && *main.Talents != ""
	}
	if spec != "augmentation-evoker" {
		return count == 1
	}
	if count != 1+len(augmentationRaid) {
		return false
	}
	main := actor(0)
	if main.Specialization != "Augmentation Evoker" || main.Level != 90 || (main.Role != "spell" && main.Role != "auto") ||
		main.Talents == nil || *main.Talents == "" || main.Race == "" || main.Race == "none" {
		return false
	}
	for i, expected := range augmentationRaid {
		ally := actor(i + 1)
		if ally.Specialization != "Unknown" || ally.Race != "none" || ally.Level != main.Level ||
			ally.Talents == nil || *ally.Talents != "" || ally.Name != expected.name || ally.Role != expected.role {
			return false
		}
	}
	return true
}
