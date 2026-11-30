LOCAL_DATA_PATH = $(shell realpath $(dir $(lastword $(MAKEFILE_LIST)))../hansel-data)
# (or export LOCAL_DATA_PATH env var if different from above)

# for temporary local builds with full data
run:
	docker build . -f Dockerfile.dev -t  hansel-dev:debug
	docker run \
	  --rm \
	  -it \
	  -p 5052:5052 \
	  -v $(LOCAL_DATA_PATH):/app/static/data \
	  --name hansel-dev \
	  hansel-dev:debug

# for official prod and stg builds uploaded to Docker Hub

# to use: VERSION={version} make run-official where {version} does NOT end in -dev# or -rc#
run-official:
	docker run \
	  --rm \
	  -it \
	  -p 5050:5050 \
	  -v $(LOCAL_DATA_PATH):/app/static/data \
	  tylergneill/hansel-app:$(VERSION)

# to use: VERSION={version} make run-official-stg where {version} does end in -dev# or -rc#
run-official-stg:
	docker run \
	  --rm \
	  -it \
	  -p 5051:5051 \
	  -v $(LOCAL_DATA_PATH):/app/static/data \
	  tylergneill/hansel-app:$(VERSION)

test:
	pytest tests/ -v -m "not visual" -k "chrome-macos"
	HEADED=1 SLOW_MO=750 pytest tests/ -v -m visual -k "chrome-macos"

test-all-platforms:
	pytest tests/ -v

# serve-lan: run the dev server where other devices can reach it (a phone on the
# same Wi-Fi, or a Parallels VM), and print the addresses to open there.
# It listens on every interface, so the interactive debugger is off: anyone on
# the network could otherwise run code through it. Reload on save stays on
# (FLASK_DEBUG=1 is needed for templates to reload too).
# Like launch.sh, it serves the dummy data in static/data.
# macOS may ask once whether Python may accept incoming connections: allow it.
LAN_PORT ?= 5052
serve-lan:
	@echo "Open on a phone (same Wi-Fi):  http://$$(ipconfig getifaddr en0 || ipconfig getifaddr en1):$(LAN_PORT)/"
	@echo "Open in a Parallels VM:        http://10.211.55.2:$(LAN_PORT)/"
	FLASK_APP=flask_app.py FLASK_DEBUG=1 python -m flask run --host=0.0.0.0 --port=$(LAN_PORT) --reload --no-debugger

free-server-port:
	kill $$(lsof -ti tcp:5052)

# Cancels the built-in shell script rule
%: %.sh