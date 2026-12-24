`timescale 1ns/1ps
// 27 MHz / 234 = 115385 baud, +0.16% relative to 115200. 8N1.
module uart #(parameter DIV=234)(
 input clk, input rx, output tx, output reg [7:0] data=0, output reg valid=0,
 input [7:0] send, input start, output busy);
 reg [1:0] sync=3;
 reg [7:0] rc=0, tc=0, bits=0;
 reg [3:0] ri=0, ti=0;
 reg [9:0] shift=10'h3ff;
 assign tx=shift[0];
 assign busy=ti!=0;
 always @(posedge clk) begin
   sync<={sync[0],rx};
   valid<=0;
   if(!ri) begin
     if(!sync[1]) begin ri<=1; rc<=DIV/2; end
   end else if(rc!=0) rc<=rc-1;
   else begin
     rc<=DIV-1;
     if(ri==1) ri<=sync[1]?0:2;
     else if(ri==10) begin data<=bits; valid<=sync[1]; ri<=0; end
     else begin bits<={sync[1],bits[7:1]}; ri<=ri+1; end
   end
   if(!ti) begin
     if(start) begin shift<={1'b1,send,1'b0}; ti<=10; tc<=DIV-1; end
   end else if(tc!=0) tc<=tc-1;
   else begin shift<={1'b1,shift[9:1]}; ti<=ti-1; tc<=DIV-1; end
 end
endmodule
