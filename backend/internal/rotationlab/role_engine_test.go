package rotationlab

import (
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
)

func TestRoleEngineAdmissionAndIsolation(t *testing.T) {
	binary, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	primary, err := NewSimCEngine(binary, "", 750)
	if err != nil {
		t.Fatal(err)
	}
	h := NewWorkerHandler(primary)
	selectEngine := func(build string) (SimulationEngine, int) {
		req := httptest.NewRequest("POST", "/", nil)
		if build != "" {
			req.Header.Set(roleBuildHeader, build)
		}
		w := httptest.NewRecorder()
		engine := h.farmEngine(w, req)
		return engine, w.Code
	}
	if picked, code := selectEngine(roleBuild); picked != nil || code != 503 {
		t.Fatal("missing binary fell back to primary")
	}
	if err := primary.ConfigureRoleEngine(binary); err != nil {
		t.Fatal(err)
	}
	role := primary.roleEngine
	if role == primary || role.limit != primary.limit || role.waiting != primary.waiting || role.profileDir != "" {
		t.Fatal("independent engine must share admission only")
	}
	primary.storeBaseline("probe", 123)
	if len(role.baseline) != 0 {
		t.Fatal("role engine reused market control")
	}
	for _, build := range []string{"", "wrong", roleBuild} {
		picked, code := selectEngine(build)
		if build == "" && picked != primary || build == "wrong" && (code != 503 || picked != nil) || build == roleBuild && picked != role {
			t.Fatal(build, code)
		}
	}

}

func TestFarmEngineIdentity(t *testing.T) {
	for _, label := range []string{"SimulationCraft 1210-01 · 18428cd", roleEngineLabel} {
		r := httptest.NewRequest("POST", "/", nil)
		w := httptest.NewRecorder()
		r.Header.Set(roleBuildHeader, roleBuild)
		ok := confirmFarmBuild(w, r, label)
		if ok != (label == roleEngineLabel) || ok != (w.Header().Get(roleBuildHeader) == roleBuild) {
			t.Fatal(label)
		}
	}
	h := NewWorkerHandler(DeterministicEngine{})
	req := httptest.NewRequest(http.MethodPost, "/v1/wow/gear/variants", strings.NewReader("{}"))
	req.Header.Set(roleBuildHeader, roleBuild)
	rec := httptest.NewRecorder()
	h.resolveVariants(rec, req)
	if rec.Code != 503 || !strings.Contains(rec.Body.String(), "farm_build_unavailable") {
		t.Fatal(rec.Body.String())
	}
}
