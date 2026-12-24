`timescale 1ns/1ps
// Independent pulse decoder for the isolated rehearsal bitstream. It
// sees only the engine's wire level and timing, never its instruction RAM.
module observer(input clk, input start, input active, input level,
                input [7:0] ticks, output reg [7:0] index=0,
                output reg [8:0] decoded=0, output reg valid=0,
                output reg fault=0);
 reg [9:0] width=0;
 reg [3:0] pos=0;
 reg [8:0] shift=0;
 wire [9:0] u={2'b0,ticks};
 wire one=width==(u<<2);
 always @(posedge clk) begin
    valid<=0;
    if (start) begin
       index<=0; pos<=0; width<=0; fault<=0; shift<=0;
    end else if (active) begin
       if (!level) begin
          if (&width) fault<=1;
          else width<=width+1;
       end else if (width!=0) begin
          width<=0;
          if (width!=u && !one) fault<=1;
          if (pos==9) begin
             if (one || index>=254) fault<=1;
             decoded<=shift; valid<=1; index<=index+2; pos<=0;
          end else begin
             shift<={shift[7:0],one}; pos<=pos+1;
          end
       end
    end else if (width!=0 || pos!=0) fault<=1;
 end
endmodule

// Only the onboard UART, clock and indicator are exposed. No J14 ports.
module rehearsal(input clk, input rx, output tx, output led_n);
 top #(.REHEARSAL(1)) core(.clk(clk),.rx(rx),.tx(tx),.probe(4'b0),
                          .drive(),.led_n(led_n));
endmodule
