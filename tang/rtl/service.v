`timescale 1ns/1ps
// Separate service bitstream only. T6 controls a high-side switch, never VCC.
// R8 senses the target rail. T7 is an open-drain wake request, never high.
module service_guard #(parameter MS=27000)(
 input clk, input rail, input execute, input [7:0] op, input [7:0] key,
 input [7:0] bytes_in, output reg enable=0, output pulse, output ready,
 output [7:0] status, output accepted);
 reg [23:0] high_count=0, low_count=0, remaining=0;
 reg locked=0;
 reg lost=0;
 localparam WARM=MS*10, OFF=MS*300, WAKE=MS*150;
 assign ready=rail && high_count==WARM;
 wire discharged=!rail && low_count==OFF;
 assign pulse=ready && remaining!=0;
 assign status={1'b0,lost,locked,pulse,discharged,ready,rail,enable};
 // Pairs are command and complement, protected by the packet CRC.
 assign accepted=bytes_in==0 && key==~op && (
      op==8'h50 ||
     (op==8'h51 && !locked && !enable && discharged) ||
     (op==8'h52 && !locked && enable && !pulse) ||
     (op==8'h53 && !locked && ready && !pulse) ||
     (op==8'h54 && !locked && ready && !pulse) ||
     (op==8'h55 && locked));
 always @(posedge clk) begin
    if(rail) begin
       low_count<=0;
       if(high_count<WARM) high_count<=high_count+1;
    end else begin
       high_count<=0;
       if(low_count<OFF) low_count<=low_count+1;
       if(locked) lost<=1;
    end
    if(!ready) remaining<=0;
    else if(remaining!=0) remaining<=remaining-1;
    if(execute && accepted) case(op)
       8'h51:enable<=1;
       8'h52:enable<=0;
       8'h53:remaining<=WAKE;
       8'h54:begin locked<=1; lost<=0; end
       8'h55:locked<=0;
       default:;
    endcase
 end
endmodule
