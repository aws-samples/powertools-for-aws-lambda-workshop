# SAM build for both functions (they share this directory).
#
# The AWS Distro for OpenTelemetry (ADOT) Lambda layer attached to every function
# owns OpenTelemetry. Strands Agents SDK depends on opentelemetry-api and -sdk, so pip
# pulls them into the package; they would then shadow the layer's copies, break its
# instrumentors and replace its SigV4 exporter with an unsigned one. We install
# everything and then remove the OpenTelemetry packages: at runtime they resolve to
# /opt/python (the layer) instead.
#
# Wheels are resolved for the Lambda runtime (Linux x86_64, CPython 3.13), not for
# the machine running the build, so this works from macOS, the workshop Code Editor or CodeBuild alike.

PYTHON_VERSION := 3.13
PLATFORM_PIP := manylinux2014_x86_64
PLATFORM_UV  := x86_64-manylinux2014

define install_deps
	@if command -v uv >/dev/null 2>&1; then \
	  uv pip install --quiet --target "$(ARTIFACTS_DIR)" \
	    --python-version $(PYTHON_VERSION) --python-platform $(PLATFORM_UV) \
	    --only-binary :all: -r requirements.txt; \
	else \
	  python3 -m pip install --quiet --target "$(ARTIFACTS_DIR)" \
	    --python-version $(PYTHON_VERSION) --platform $(PLATFORM_PIP) --implementation cp \
	    --only-binary=:all: -r requirements.txt; \
	fi
	@rm -rf "$(ARTIFACTS_DIR)"/opentelemetry "$(ARTIFACTS_DIR)"/opentelemetry_*
	@cp -R *.py data "$(ARTIFACTS_DIR)/"
	@echo "Packaged without OpenTelemetry: the ADOT layer provides it."
endef

build-OperationsAgentFunction:
	$(install_deps)

build-AlarmIntakeFunction:
	$(install_deps)
