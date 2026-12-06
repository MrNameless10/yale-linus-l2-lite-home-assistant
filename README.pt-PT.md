# Yale Linus L2 Lite + Home Assistant por Bluetooth

[English](README.md)

Ligar uma **Yale Linus Smart Lock L2 Lite** (com o teclado Linus) ao Home Assistant através de um
**proxy Bluetooth com uma ESP32 de ~10 €**, e ir além de trancar e abrir: **gravar códigos no
teclado** e **saber quem abriu a porta e como**. As duas coisas funcionam no L2 Lite, mas não com a
biblioteca Bluetooth atual (`yalexs-ble`) tal como está. Este repositório tem:

- a **configuração ESPHome** do proxy ([`esphome/`](esphome));
- um **pacote Python** pequeno e sem dependências, `yale_l2lite`, que junta códigos do teclado e o
  histórico à fechadura que o Home Assistant já gere ([`src/`](src/yale_l2lite));
- as **notas do protocolo**, byte a byte, tiradas de uma fechadura real
  ([`docs/protocol.md`](docs/protocol.md), em inglês).

Testado em dezembro de 2026 com Home Assistant 2026.11, ESPHome 2026.11, `yalexs-ble` 4.1.2 e o
firmware 1.4.4 da fechadura.

## O que funciona

| | |
|---|---|
| Trancar, abrir e estado | ✅ integração *Yale Access Bluetooth*, que já vem no Home Assistant |
| Gravar e apagar códigos do teclado | ✅ `yale_l2lite.set_code` / `clear_code` (confirmado na porta) |
| Histórico: código e posição usados, códigos errados, manípulo, botão do teclado, app | ✅ `yale_l2lite.read_log` / `parse` |
| Bateria | ✅ a partir do histórico (o sensor de bateria da integração fica vazio) |
| Ler os códigos que já existem | ❌ a fechadura responde sempre "vazio" |
| Estado em tempo real por Bluetooth sem "sempre ligado" | ❌ a fechadura não avisa quando muda ([porquê](docs/protocol.md#advertisements-no-real-time-state)) |

## Material

- **Yale Linus Smart Lock L2 Lite** e o teclado Linus.
- Uma placa **ESP32** com Bluetooth. Testado: ESP32 DevKit V1 (ESP32-D0WD-V3, 4 MB, USB-C CP2102).
- Um carregador USB de telemóvel (5 V, 1 A) **perto da porta**. A porta USB de uma TV pode desligar
  em standby.

## Instalar o proxy

### 1. Gravar a ESP32

1. Instala o [ESPHome](https://esphome.io/guides/installing_esphome/): `pip install esphome`.
2. Copia [`esphome/secrets.yaml.example`](esphome/secrets.yaml.example) para `esphome/secrets.yaml`
   e preenche (o ficheiro mostra como gerar a chave). O `secrets.yaml` fica fora do git.
3. Liga a placa por USB e corre:
   ```bash
   esphome run esphome/yale-ble-proxy.yaml
   ```
   Se não ligar, carrega em **BOOT** quando começar a gravar.

O firmware **não tem a senha do Wi-Fi**. Define-a depois de gravar:
- em <https://web.esphome.io> no Chrome: **Connect** e **⋮ → Configure Wi-Fi**
  (não carregues em *Install*, que substitui este firmware); ou
- ligando-te ao hotspot **Yale BLE Proxy** com o telemóvel e escolhendo a tua rede.

A placa tem de ficar **na mesma rede que o Home Assistant**, em 2,4 GHz.

### 2. Juntar ao Home Assistant

O Home Assistant encontra a placa em *Definições → Dispositivos e Serviços*. Adiciona-a com a
`api_encryption_key` do `secrets.yaml`; passa a funcionar como scanner Bluetooth.

### 3. Juntar a fechadura

Se a integração **Yale** (nuvem) estiver configurada com a conta dona da fechadura, ela aparece em
**Yale Access Bluetooth** com a chave offline já preenchida: só tens de confirmar. Se não, vê a
[documentação da integração](https://www.home-assistant.io/integrations/yalexs_ble/).

### 4. Ver o sinal

*Definições → Dispositivos e Serviços → Bluetooth → Configurar → Monitor de anúncios*: procura a
fechadura e tenta ficar **acima de -75 dBm**. O que medimos:

- uma **capa de metal** na ESP32 tirou ~30 dB (-66 → -94 dBm);
- a **-90 dBm**, trancar às vezes acabava em *encravada → destrancada*;
- com as definições de origem, o ESPHome ouve ~9% do tempo; esta configuração ouve sempre.

### 5. O botão da placa (opcional)

O botão BOOT dá **clique** e **duplo clique** como entidade de evento (ex.: "clique → trancar a
porta"). Mantido **10 s**, esquece o Wi-Fi e volta a abrir o hotspot. O LED azul pisca enquanto não
há Wi-Fi ou ligação ao Home Assistant.

## O pacote `yale_l2lite`

```bash
pip install "yale-l2lite @ git+https://github.com/MrNameless10/yale-linus-l2-lite-home-assistant"
```

Não tem dependências: trabalha sobre o `PushLock` que a `yalexs-ble` (e por isso a integração do
Home Assistant) já gere, por isso há uma só ligação Bluetooth à fechadura. O exemplo, a lista de
funções e os cuidados estão no [README em inglês](README.md#the-yale_l2lite-package). O essencial:

- **Ler o histórico esvazia-o**: a app Yale Home deixa de mostrar o que leste.
- Não dá para ler códigos, por isso não se vê que posições a Yale Home usa. Usa uma zona tua (na
  nossa fechadura a Yale Home usou números baixos; usamos 100–199).
- Os códigos gravados assim não aparecem na app Yale Home.
- Usa partes privadas da `yalexs-ble`; os testes de compatibilidade fixam a versão verificada.

## Estado em tempo real

O anúncio Bluetooth do L2 Lite nunca muda, por isso o Home Assistant só sabe de uma mudança feita na
porta quando volta a ligar-se. Opções:

- ler o histórico de poucos em poucos minutos e atualizar o estado na mesma ligação (gasta pouco,
  apanha tudo, com alguns minutos de atraso): é o que fazemos, de 10 em 10 minutos;
- a opção **sempre ligado** da integração: imediato, mas gasta mais bateria;
- **Matter over Thread**, que o L2 Lite suporta: pensado para aparelhos a pilhas, precisa de um
  router Thread. Ainda não testado.

## Desenvolvimento

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]" "yalexs-ble==4.1.2"
ruff check . && ruff format --check . && mypy && pytest
```

Os testes usam tramas reais da fechadura e um `PushLock` simulado: não é preciso fechadura.
Contribuições são bem-vindas, sobretudo **registos de outros modelos Linus ou versões de firmware**.

## Segurança

Sem ligação à Yale nem à ASSA ABLOY. Isto controla uma porta a sério: testa com alguém na porta, tem
sempre uma chave ou outra forma de entrar, e lembra-te de que quem tiver acesso ao teu Home Assistant
pode gerir os códigos da porta. Licença MIT.
