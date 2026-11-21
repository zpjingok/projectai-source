AQ.Ab8RN6KXcC2GnbBUvPHmEgOftdolfNOl-jPI9jUnzn7E7hyuwA

echo 'export GEMINI_API_KEY="AQ.Ab8RN6KXcC2GnbBUvPHmEgOftdolfNOl-jPI9jUnzn7E7hyuwA"' >> ~/.zshrc
source ~/.zshrc


# 指定默认使用的模型和提供商
model = "gemini-2.5-pro"
model_provider = "gemini"

[model_providers.gemini]
name = "Google Gemini"
# Google 官方提供的 OpenAI 兼容接口地址
base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"
# 指向第一步设置的环境变量名
env_key = "GEMINI_API_KEY"




curl -s "https://generativelanguage.googleapis.com/v1beta/models?key=$GEMINI_API_KEY" | grep '"name":'