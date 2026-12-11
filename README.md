# Tarefas por prioridade

Aplicativo desktop Linux em Python e GTK 3. Crie, edite, conclua, reabra e exclua cards. Cada card tem título, descrição opcional, prioridade de 1 a 10 e data de criação editável, preenchida com a data de hoje em cards novos. Os cards pendentes vêm primeiro, com a prioridade 1 no topo. Use os filtros para selecionar o status e a prioridade. Cards de versões anteriores exibem a data como não registrada.

## Instalação no Linux

Você precisa de uma sessão gráfica Linux, Python 3.9 ou superior, PyGObject e GTK 3. No Debian ou Ubuntu, instale as dependências e baixe o projeto:

```bash
sudo apt install git python3 python3-gi gir1.2-gtk-3.0
git clone https://github.com/lazhcsilva/todo-prioridades.git
cd todo-prioridades
/usr/bin/python3 instalar.py
```

Se baixar pelo botão **Code → Download ZIP** do GitHub, extraia o arquivo, abra um terminal na pasta extraída e execute `/usr/bin/python3 instalar.py`.

Depois, procure **Tarefas por prioridade** no menu de aplicativos. O script registra o atalho e o ícone para seu usuário, sem `sudo`. Em outras distribuições, instale os pacotes equivalentes a Python, PyGObject e GTK 3 antes de executar o script.

O atalho aponta para a pasta baixada. Guarde-a em um local definitivo. Se mover a pasta, execute o instalador novamente. Se preferir iniciar pelo terminal, rode `/usr/bin/python3 app.py` na pasta do projeto.

O banco SQLite fica em `$XDG_DATA_HOME/todo-prioridades/tarefas.sqlite3`, normalmente em `~/.local/share/todo-prioridades/tarefas.sqlite3`.

## Prazos, busca e prioridade

- Adicione um prazo opcional no formato DD/MM/AAAA ao criar ou editar um card.
- Cards pendentes recebem as indicações **Vence hoje** e **Atrasado**. O filtro de prazo pode ser combinado com os filtros de status e prioridade e com a busca.
- A busca consulta título, descrição e número do chamado e diferencia letras acentuadas de letras sem acento, independentemente de maiúsculas ou minúsculas.
- Use o seletor de prioridade no próprio card para alterar sua posição na lista.
- Entre cards pendentes da mesma prioridade, os mais antigos vêm primeiro. A regra vale separadamente para os cards antecipados e os demais. Cards sem data ficam por último dentro da mesma prioridade.

## Passar na frente

Clique em **Passar na frente** para mover um card pendente à frente dos demais sem alterar a prioridade numérica. O motivo sugerido é **Solicitado pela liderança** e pode ser editado ou deixado em branco. Se houver vários cards marcados, eles seguem a ordem numérica entre si. Use **Voltar à ordem por prioridade** para desfazer a marcação. Concluir o card também encerra a marcação.

## Chamados do Redmine

Digite apenas o número do chamado no título, por exemplo `12345` ou `#12345`, para gerar o link do Redmine automaticamente. Se quiser um título descritivo, informe o número no campo **Número do chamado**. Um novo afazer em texto sem chamado recebe prazo para hoje quando o prazo está em branco. Você pode informar outra data ao criar o afazer ou alterar o prazo depois.

Use a busca para localizar um chamado pelo número, com ou sem `#`. **Abrir no Redmine** monta o endereço oficial a partir do número do chamado e abre o navegador, onde continuam o login e a autenticação de dois fatores. Endereços externos de cards antigos ou importados não são usados para abrir chamados.

O **Status do Redmine** é preenchido manualmente no card e pode ser filtrado junto com a prioridade. Por exemplo, selecione **Retornando Informação** e **2** para ver apenas os chamados nessa situação com prioridade 2. Use **Passar na frente** para antecipar um retorno quando necessário.

Use **Exportar chamados** para salvar um arquivo de texto com os chamados pendentes na ordem da fila geral. O relatório inclui número, cliente, prioridade pessoal, data de abertura e status do Redmine. Ele abrange todos os chamados pendentes, independentemente dos filtros selecionados.

## Clientes e SLA

Digite ou selecione um cliente ao editar o card. Ao salvar, o nome passa a aparecer no seletor e no filtro. A criticidade do SLA é independente da prioridade pessoal. Informe início e vencimento, quando disponíveis, no formato DD/MM/AAAA HH:MM. O vencimento é informado manualmente.

A visão **SLA** ordena cards pendentes pelo vencimento, com os cards sem vencimento no fim. Se houver um perfil local, a visão filtra pelo cliente do perfil e usa a ordem configurada das criticidades para desempatar prazos iguais.

Opcionalmente, configure clientes e um perfil em `$XDG_CONFIG_HOME/todo-prioridades/clientes.json` (por padrão, `~/.config/todo-prioridades/clientes.json`). Exemplo fictício, com as criticidades da mais alta para a mais baixa:

```json
{
  "clientes": ["Cliente Exemplo", "Cliente Demonstração"],
  "sla": {
    "cliente": "Cliente Exemplo",
    "criticidades": {
      "U": "Urgente",
      "N": "Normal"
    }
  }
}
```

Mantenha a configuração fora do repositório e reabra o app depois de editá-la. Os backups dos cards podem conter nomes de clientes e criticidades registradas. Guarde-os fora do repositório também.

## Tempo trabalhado, status e espera

- Use **Iniciar cronômetro** e **Pausar cronômetro** no card. Iniciar em outro card pausa a sessão anterior. O total inclui o intervalo até a pausa, mesmo se o app tiver sido fechado. Em **Histórico de tempo**, você pode corrigir início e término ou registrar uma sessão manualmente.
- As mudanças de status feitas no app iniciam e encerram os períodos de status. Ao escolher **Aguardando Informação**, você pode indicar de quem depende o retorno. O histórico mostra esse intervalo em tempo corrido e em horas úteis pela sua jornada. Para corrigir a hora do retorno, edite o término do período em **Histórico de tempo**.
- Abra **Jornada** para ajustar os turnos por dia e as exceções por data. O padrão é de segunda a sexta, das 08:00 às 12:00 e das 13:00 às 17:00. As horas úteis são recalculadas com a jornada configurada.
- Os horários são locais e têm precisão de minuto. Os cards antigos passam a ter histórico nas próximas alterações. Para registrar uma espera anterior manualmente, use **Registrar espera**.

## Backup e restauração

No menu **Backup**, selecione **Salvar backup…** para exportar todos os cards, clientes, histórico e jornada em um arquivo JSON. Para usar a cópia em outra máquina, selecione **Restaurar backup…** e abra o arquivo. A restauração substitui todos os cards locais após confirmação. Os backups JSON têm limite de 16 MiB, 10.000 cards e limites de tamanho para campos de texto, aplicados também ao salvar cards. A exportação valida a cópia antes de gravá-la. Se houver chamados duplicados em uma base antiga, corrija os cards indicados pelo aviso e tente exportar novamente. O aplicativo restringe o acesso à pasta de dados e ao banco ao usuário atual. Novos backups também são salvos com permissões privadas.

## Estrutura do projeto

- `app.py` inicia o aplicativo GTK.
- `instalar.py` registra o atalho no menu do Linux.
- `interface.py` implementa a janela, os cards, os filtros e os diálogos.
- `tarefas.py` define o modelo do card e as regras de ordenação e prazo.
- `redmine.py` define os status e resolve os números e links dos chamados.
- `repositorio.py` concentra as operações SQLite e as migrações.
- `backup.py` exporta e valida os arquivos JSON para restauração.
- `tempo.py` calcula as durações. `historico.py` persiste os períodos, e `interface_tempo.py` implementa os diálogos de tempo e jornada.
