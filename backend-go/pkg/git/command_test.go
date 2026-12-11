package git

import "testing"

func TestRefusedPush(t *testing.T) {
	protected := func() ([]string, error) { return []string{"main", "release"}, nil }
	refused := []string{
		"git push",
		"git push origin",
		"git push origin main",
		"git push origin HEAD",
		"git push --force origin feature",
		"git push -f origin feature",
		"git push origin +feature",
		"git push origin :feature",
		"git push --delete origin feature",
		"git push --mirror",
		"git -c push.default=current push origin feature",
		"git -c alias.x=push push origin main",
		// A leading assignment is stepped over, so these are read as the pushes they are
		"CI=1 git push --force origin main",
		"CI=1 git push origin :main",
		"CI=1 git push --delete origin main",
		"CI=1 git push origin HEAD:main",
		"GIT_TRACE=1 git push --mirror",
		"CI=1 git -c push.default=current push origin feature",
		"CI=1 FOO=bar git push --force origin main",
		"CI=1 git push --force origin main && CI=1 git push origin main",
	}
	for _, command := range refused {
		if problem, err := RefusedPush(command, protected); err != nil || problem == "" {
			t.Errorf("%q was allowed", command)
		}
	}
	allowed := []string{
		"git push origin feature",
		"git push origin HEAD:capri/fix",
		"git status",
		"git commit -m wip && git push origin HEAD:capri/fix",
		"git log --oneline | head",
		// Assignments are stepped over to find the command's own name, not to run the push
		"FOO=1 git status",
		"CI=1 git push origin feature",
		"A=1 B=2 git push origin HEAD:capri/fix",
	}
	for _, command := range allowed {
		if problem, err := RefusedPush(command, protected); err != nil || problem != "" {
			t.Errorf("%q was refused: %s %v", command, problem, err)
		}
	}
}
