FROM ghcr.io/all-hands-ai/openhands:main
USER root
RUN apt-get update -qq && apt-get install -y -qq tmux git && rm -rf /var/lib/apt/lists/*
RUN python3 -c "p='/app/openhands/llm/fn_call_converter.py'; s=open(p).read(); assert 'missing_params = required_params - found_params' in s; s=s.replace('missing_params = required_params - found_params', 'missing_params = (required_params - {\"security_risk\"}) - found_params'); open(p,'w').write(s)"
