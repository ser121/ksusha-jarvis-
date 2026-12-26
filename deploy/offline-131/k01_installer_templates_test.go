package installer_test

import (
 "bytes"
 "os"
 "path/filepath"
 "regexp"
 "strings"
 "testing"
 "text/template"
)
func source(t *testing.T) string {
 t.Helper(); name:=os.Getenv("K01_INSTALLER"); if name=="" {t.Fatal("Set K01_INSTALLER")}; b,e:=os.ReadFile(name);if e!=nil{t.Fatal(e)};return string(b)
}
func templateFrom(t *testing.T, pattern string, pred func(string) bool) *template.Template {
 t.Helper(); var found []string; for _,m:=range regexp.MustCompile(pattern).FindAllStringSubmatch(source(t),-1){if pred(m[1]){found=append(found,m[1])}}
 if len(found)!=1{t.Fatalf("Expected one matching installer template, got %d",len(found))};return template.Must(template.New("installer").Option("missingkey=error").Parse(found[0]))
}
func execute(tpl *template.Template,d map[string]any)(string,error){var b bytes.Buffer;err:=tpl.Execute(&b,d);return b.String(),err}
func TestCgroupDockerFieldCase(t *testing.T){
 tpl:=templateFrom(t,`docker info --format '([^']+)'`,func(s string)bool{return strings.Contains(s,"MemoryLimit")})
 info:=map[string]any{"MemoryLimit":true,"SwapLimit":true,"CPUCfsQuota":true,"PidsLimit":true};got,err:=execute(tpl,info)
 if err!=nil||got!="true true true true"{t.Fatalf("actual Docker field case did not pass: %q, %v",got,err)}
 info["CPUCfsQuota"]=false;got,err=execute(tpl,info);if err!=nil||got!="true true false true"{t.Fatalf("false quota must not pass: %q, %v",got,err)}
 delete(info,"CPUCfsQuota");info["CpuCfsQuota"]=true;if _,err:=execute(tpl,info);err==nil{t.Fatal("missing correctly cased field was accepted")}
}
func TestProductionFingerprintMissingHealth(t *testing.T){
 tpl:=templateFrom(t,`docker container inspect --format '([^']+)' ksyusha-k01 ksyusha-backend`,func(string)bool{return true})
 for _,tc:=range []struct{name string;present bool;health any;want string;fail bool}{
  {"absent health",false,nil,"none",false},{"null health",true,nil,"none",false},{"healthy",true,map[string]any{"Status":"healthy"},"healthy",false},
  {"unhealthy",true,map[string]any{"Status":"unhealthy"},"unhealthy",false},{"starting",true,map[string]any{"Status":"starting"},"starting",false},{"missing status",true,map[string]any{},"",true},
 }{t.Run(tc.name,func(t *testing.T){state:=map[string]any{"StartedAt":"synthetic-time","Running":true};if tc.present{state["Health"]=tc.health};data:=map[string]any{"Id":"synthetic-container","Image":"synthetic-image","RestartCount":0,"State":state};got,err:=execute(tpl,data);if tc.fail{if err==nil{t.Fatalf("malformed Health accepted: %q",got)};return};want:="synthetic-container|synthetic-image|synthetic-time|0|true|"+tc.want;if err!=nil||got!=want{t.Fatalf("got %q, %v; want %q",got,err,want)}})}
}
func TestStageHealthRemainsStrict(t *testing.T){
 tpl:=templateFrom(t,`docker inspect --format '([^']+)'`,func(s string)bool{return s=="{{.State.Health.Status}}"});if _,err:=execute(tpl,map[string]any{"State":map[string]any{}});err==nil{t.Fatal("missing stage Health accepted")};got,err:=execute(tpl,map[string]any{"State":map[string]any{"Health":map[string]any{"Status":"healthy"}}});if err!=nil||got!="healthy"{t.Fatalf("healthy stage rejected: %q %v",got,err)}
}

// Parse the exact HTTPS launcher's template with Docker's missingkey error behavior.
// This also verifies stopped prior-stage fingerprints are not silently omitted.
func TestHTTPSPreviewProductionFingerprint(t *testing.T){
 for _, variant:=range [][]string{{"https-preview-131","K01-https-131-launch.py"},{"https-dns-preview-132","K01-https-dns-132-launch.py"}} {
 t.Run(variant[0],func(t *testing.T){
 name:=filepath.Join(filepath.Dir(os.Getenv("K01_INSTALLER")),"..",variant[0],variant[1])
 b,err:=os.ReadFile(name);if err!=nil{t.Fatal(err)}
 matches:=regexp.MustCompile(`(?m)^PRODUCTION_FINGERPRINT = '([^']+)'$`).FindAllStringSubmatch(string(b),-1)
 if len(matches)!=1{t.Fatalf("Expected one HTTPS production fingerprint, got %d",len(matches))}
 tpl:=template.Must(template.New("https").Option("missingkey=error").Parse(matches[0][1]))
 for _,tc:=range []struct{name string;running,present bool;health any;want string;fail bool}{
  {"production absent health",true,false,nil,"true|none",false},
  {"production null health",true,true,nil,"true|none",false},
  {"production healthy",true,true,map[string]any{"Status":"healthy"},"true|healthy",false},
  {"production unhealthy",true,true,map[string]any{"Status":"unhealthy"},"true|unhealthy",false},
  {"production starting",true,true,map[string]any{"Status":"starting"},"true|starting",false},
  {"malformed health",true,true,map[string]any{},"",true},
  {"stopped prior stage without health",false,false,nil,"false|none",false},
  {"stopped prior stage with health",false,true,map[string]any{"Status":"unhealthy"},"false|unhealthy",false},
 }{t.Run(tc.name,func(t *testing.T){
  state:=map[string]any{"StartedAt":"synthetic-time","Running":tc.running};if tc.present{state["Health"]=tc.health}
  data:=map[string]any{"Id":"synthetic-container","Image":"synthetic-image","RestartCount":0,"State":state}
  got,err:=execute(tpl,data);if tc.fail{if err==nil{t.Fatalf("malformed Health accepted: %q",got)};return}
  want:="synthetic-container|synthetic-image|synthetic-time|0|"+tc.want
  if err!=nil||got!=want{t.Fatalf("got %q, %v; want %q",got,err,want)}
  again,err:=execute(tpl,data);if err!=nil||again!=got{t.Fatalf("unstable fingerprint: %q %v",again,err)}
  data["RestartCount"]=1;changed,err:=execute(tpl,data);if err!=nil||changed==got{t.Fatalf("restart not fingerprinted: %q %v",changed,err)}
 })}
 })}
}
