# Baseline RTL 계약

`baseline_top`은전체patch를버퍼에저장한뒤49-lane engine에tile을하나씩보낸다.
엔진은II1,7registerstage이며수락edge0기준출력offset6이다. Top은one-outstanding이라II1throughput을활용하지않는다.
Streaming/overlap·ringbuffer·V25H의845cycle을복제한controller가아니다. 이후전후비교에같은controller를유지한다.

## configuration

| 포트 | 내용 |
|---|---|
| clk/rst_n | 상승edge,동기active-lowreset |
| cfg_valid/cfg_ready | 둘다1인edge에서parameterwrite;IDLE에서만ready |
| cfg_kind[3:0] | 0=q1,1=q2,2=qfc,3=b1,4=b2,5=bfc,6=s1,7=s2 |
| cfg_addr[9:0] | q1:0..99,q2:0..799,qfc:0..383,b1:0..3,b2:0..7,bfc:0..2,shift:0 |
| cfg_data[31:0] | weight는하위8bit signed,bias는signed32,shift는unsigned0..31 |
| config_error | 범위를벗어난write의stickyflag;reset으로clear |

전체설정은1301write다. Export의`config_writes.mem`52bitword는kind[51:48],address[47:32],data[31:0]다.
주소는낮은10bit를port로보낸다. 실제생성주소는0..799다. 첫start전에weight·bias·shift를모두설정한다.
설정메모리는reset으로초기화하지않으며완전설정여부를검사하는bitmap회로도없다. Host가전체loading을책임진다.
Reset후에도재설정한다. cfg_valid와start가동시에1이면write를우선한다.
Weight/bias입력은실제로작동하고Runtime G-transform으로사용된다. 추론중write는수락되지않는다.

## patch protocol

Start는IDLE에서새transaction을시작한다. 다음cycle부터in_ready를보고784개행우선pixel을보낸다.
in_valid와in_ready가함께1인edge마다pixel을수락한다. Start와첫pixel은같은edge에수락되지않는다.
Busy는IDLE외상태다. 입력stall허용. Codec/profile port는없다.

Out_valid는결과준비후out_ready까지유지한다. Logits[31:0]=class0,[63:32]=class1,[95:64]=class2각signed32,
class_id는2bit다. 출력hold중안정적이다. 다음start는결과소비후IDLE복귀한다음보낸다.

## 계산과메모리

Input784byte,Pool1은576×11bit,Pool2는128×11bit다. Weight layout은OIHW,flatten은CHW다.
Conv1은4×144=576request,Conv2는8×4×16=512request다. FC는class당48+48+32=3chunk,
마지막16lane은0이고총9request다. V25H후속SP2에서는term0/term1을별도request로보내야한다.

모든5x5계수,49변환lane,4/8채널이활성이다. 허용입력범위기준AW14/BW12/PW26공통폭을사용한다.
Inverse중간과누산·score는S32다. Conv2는4inputchannel을모두더한뒤각output에bias/RNE/ReLUclip을
수행하고그네값을max한다. Pool을quant앞으로옮기는fusion을baseline에서명시적으로쓰지않는다.
Score의V25H식slice·bias축소를복사하지않는다.

## 검증범위

`run_rtl.py`:실제Icarus엔진256요청과8전체추론,두weightset재설정,입력stall,출력backpressure,
NumPy와동일한score/argmax검사. 관측9587cycle은입력stall·출력hold4cycle포함이며configuration시간은제외다.
이를compute-onlylatency나실동작Fmax로인용하지않는다.

`check_export_rtl.py`:학습된baselineweight와validation4patch를동일TB에서두번load해8transaction검사한다.
학습weight의liveness는다른값으로바꾸는`run_rtl.py`에서별도검사한다. 유한한test이며formalproof가아니다.
실제훈련weight로export한뒤반드시재실행한다.
