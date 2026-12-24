`timescale 1ns/1ps
// One instruction per word: 00=data, 01=command, 02=read N, 03=idle N bit cells.
// One cell = five units. A short low is zero, a long low is one.
// A separate sense pin sees the target side of the 1k series resistor.
module swire(input clk, input start, input [7:0] ticks, input [6:0] words,
 output reg [6:0] pc=0, input [15:0] insn, input sense,
 output reg level=1, output reg active=0, output reg done=0,
 output reg [7:0] error=0, output reg [7:0] count=0,
 output reg [7:0] result=0, output reg save=0);
 localparam FETCH=0, SEND=1, PULSE=2, HIGH=3, LOW=4, GAP=5, NEXT=6, FIN=7, TURN=8;
 reg [3:0] state=0;
 reg [9:0] shift=0;
 reg [3:0] bitno=0;
 reg [7:0] left=0;
 reg [15:0] timer=0;
 reg [7:0] temp=0;
 wire [15:0] u={8'd0,ticks};
 wire [15:0] celltime=u*5;
 wire [15:0] lowtime=shift[9] ? u*4 : u;
 always @(posedge clk) begin
   done<=0; save<=0;
   if(!active) begin
     level<=1;
     if(start) begin
       active<=1; error<=0; count<=0; state<=FETCH; pc<=0;
     end
   end else case(state)
     FETCH: begin
       timer<=0; bitno<=0; left<=insn[7:0];
       case(insn[15:8])
         0,1: begin shift<={insn[8],insn[7:0],1'b0}; state<=SEND; end
         2: begin
           if(insn[7:0]==0 || {1'b0,count}+{1'b0,insn[7:0]}>255)
             begin error<=8'h11; state<=FIN; end
           else state<=PULSE;
         end
         3: begin timer<=celltime*insn[7:0]; state<=GAP; end
         default: begin error<=8'h12; state<=FIN; end
       endcase
     end
     SEND: begin
       level<=timer>=lowtime;
       if(timer==celltime-1) begin
         timer<=0; shift<={shift[8:0],1'b0}; bitno<=bitno+1;
         if(bitno==9) state<=NEXT;
       end else timer<=timer+1;
     end
     PULSE: begin
       bitno<=0; level<=0;
       if(timer==u-1) begin timer<=0; state<=TURN; end
       else timer<=timer+1;
     end
     TURN: begin
       level<=1;
       if(sense && timer>=2) begin timer<=0; state<=HIGH; end
       else if(timer>celltime) begin error<=8'h13; state<=FIN; end
       else timer<=timer+1;
     end
     HIGH: begin
       if(!sense) begin timer<=1; state<=LOW; end
       else if(timer>celltime*3) begin error<=8'h14; state<=FIN; end
       else timer<=timer+1;
     end
     LOW: begin
       if(sense) begin
         timer<=0;
         if(timer<u/3 || timer>celltime || (timer>u*2 && timer<u*3)) begin
           error<=8'h15; state<=FIN;
         end else if(bitno==8) begin
           if(timer>u*2) begin error<=8'h16; state<=FIN; end
           else begin
             result<=temp; save<=1; count<=count+1;
             timer<=celltime; state<=GAP; left<=left-1;
           end
         end else begin
           temp<={temp[6:0],timer>u*2}; bitno<=bitno+1; state<=HIGH;
         end
       end else if(timer>celltime) begin error<=8'h17; state<=FIN; end
       else timer<=timer+1;
     end
     GAP: begin
       level<=1;
       if(timer!=0) timer<=timer-1;
       else if(insn[15:8]==2 && left!=0) state<=PULSE;
       else state<=NEXT;
     end
     NEXT: begin
       level<=1;
       if(pc+1>=words) state<=FIN;
       else begin pc<=pc+1; state<=FETCH; end
     end
     default: begin level<=1; active<=0; done<=1; state<=FETCH; end
   endcase
 end
endmodule
